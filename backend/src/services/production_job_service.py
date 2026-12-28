from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import NotFoundException, ValidationException
from src.models.drama import DramaCharacterModel, DramaLocationModel, DramaPropModel
from src.models.drama_season import DramaSeasonEpisodeModel, DramaSeasonPlanModel
from src.models.production_context import ProductionContextSnapshotModel
from src.models.scene import SceneModel
from src.models.task import TaskModel
from src.models.task_detail import DramaTaskEpisodeModel, DramaTaskSceneModel, DramaTaskShotModel
from src.models.workflow import WorkflowJobModel, WorkflowStepRunModel
from src.services.production_context import ProductionContextCompiler
from src.services.provider_manager import ProviderManager
from src.services.workflow_runtime import sha256_file
from src.services.workflow_service import workflow_service


def _now():
    return datetime.now(UTC).replace(tzinfo=None)


class ProductionJobService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, task_id: str, scene_ids: list[str] | None = None) -> WorkflowJobModel:
        task = await self.session.get(TaskModel, task_id)
        if task is None:
            raise NotFoundException("Task", task_id)
        if task.editorial_status != "approved":
            raise ValidationException("Task 必须先通过审核才能生产。")
        if task.project.mode == "drama":
            await self._ensure_drama_execution_projection(task)
        selected_scene_ids = list(dict.fromkeys(scene_ids or []))
        if selected_scene_ids:
            available_scene_ids = set(
                (await self.session.scalars(
                    select(SceneModel.id).where(SceneModel.task_id == task_id)
                )).all()
            )
            unknown_scene_ids = sorted(set(selected_scene_ids) - available_scene_ids)
            if unknown_scene_ids:
                raise ValidationException("所选镜头不属于当前 Task：" + "、".join(unknown_scene_ids))
        compiler = ProductionContextCompiler(self.session)
        readiness = await compiler.readiness(task_id)
        if not readiness["ready"]:
            messages = [item["message"] for item in readiness["checks"] if item["status"] == "error"]
            raise ValidationException("生产准备未完成：" + "；".join(messages))
        active = await self.session.scalar(
            select(WorkflowJobModel.id).where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.job_type == "full_pipeline",
                WorkflowJobModel.status.in_(["queued", "running", "retrying"]),
            )
        )
        if active:
            raise ValidationException("Task 已有未完成的 WorkflowJob。")
        providers = await ProviderManager(self.session).capture_snapshot()
        workflow_config = {
            key: value
            for key, value in task.generation_settings.items()
            if key.endswith("_workflow_id") or key.endswith("_workflow_snapshot")
        }
        for kind in ("image", "video"):
            workflow_id = task.generation_settings.get(f"{kind}_workflow_id")
            if not workflow_id:
                continue
            path = workflow_service.resolve_workflow_file(workflow_id)
            if path is None or not path.is_file():
                raise ValidationException(f"显式选择的 {kind} workflow 不存在：{workflow_id}")
            workflow_config[f"{kind}_workflow_snapshot"] = {
                "id": workflow_id,
                "path": str(path),
                "sha256": await sha256_file(path),
            }
        snapshot = await compiler.compile(
            task_id,
            provider_snapshot=providers,
            workflow_config=workflow_config,
            scene_ids=selected_scene_ids or None,
        )
        job = WorkflowJobModel(
            id=f"job_{uuid4().hex[:12]}",
            task_id=task_id,
            production_context_snapshot_id=snapshot.id,
            job_type="full_pipeline",
            status="queued",
            current_stage="queued",
            progress=0,
            params={"selected_scene_ids": selected_scene_ids},
            checkpoint={},
            retry_count=0,
            max_retries=3,
            available_at=_now(),
        )
        self.session.add(job)
        task.production_status = "queued"
        await self.session.commit()
        await self.session.refresh(job)
        return job

    async def _ensure_drama_execution_projection(self, task: TaskModel) -> None:
        """Materialize approved Drama shots as the generic Scene units run by the pipeline."""
        # A season episode may already have a storyboard from an earlier
        # release. Re-run the non-destructive synchronizer so structured
        # dialogue is present and unbound speaker names can attach to the
        # now-approved character library before the snapshot is frozen.
        await self._backfill_automated_drama_storyboard(task)
        drama_scenes = list(
            (await self.session.scalars(
                select(DramaTaskSceneModel)
                .where(DramaTaskSceneModel.task_id == task.id)
                .order_by(DramaTaskSceneModel.sequence_index)
            )).all()
        )
        if not drama_scenes:
            drama_scenes = list(
                (await self.session.scalars(
                    select(DramaTaskSceneModel)
                    .where(DramaTaskSceneModel.task_id == task.id)
                    .order_by(DramaTaskSceneModel.sequence_index)
                )).all()
            )
        scene_ids = [scene.id for scene in drama_scenes]
        drama_shots = list(
            (await self.session.scalars(
                select(DramaTaskShotModel)
                .where(
                    DramaTaskShotModel.scene_id.in_(scene_ids),
                    DramaTaskShotModel.approval_status == "approved",
                )
                .order_by(DramaTaskShotModel.sequence_index)
            )).all()
        ) if scene_ids else []
        if not drama_shots:
            raise ValidationException("Drama Task 至少需要一个已审批 Shot 才能创建生产任务。")
        existing = list(
            (await self.session.scalars(
                select(SceneModel).where(SceneModel.task_id == task.id)
            )).all()
        )
        projected_shot_ids = {
            str((scene.production_metadata or {}).get("drama_shot_id"))
            for scene in existing
            if (scene.production_metadata or {}).get("execution_projection") == "drama_shot"
        }
        # Early versions used the Drama Shot ID itself for the projected Scene.
        # Treat that stable legacy shape as a projection too, otherwise a new
        # canonical Scene is appended for the same shot on the next run.
        projected_shot_ids.update(
            scene.id for scene in existing if scene.id in {shot.id for shot in drama_shots}
        )
        for index, shot in enumerate(drama_shots):
            visual_prompt, resource_ids = await self._drama_visual_prompt(task, shot)
            if shot.id in projected_shot_ids:
                projected = next(
                    (
                        scene
                        for scene in existing
                        if (scene.production_metadata or {}).get("drama_shot_id") == shot.id
                        or scene.id == shot.id
                    ),
                    None,
                )
                if projected is not None and not projected.media_asset_id:
                    projected.visual_prompt = visual_prompt
                    projected.production_metadata = {
                        **(projected.production_metadata or {}),
                        "drama_resource_ids": resource_ids,
                    }
                continue
            self.session.add(
                SceneModel(
                    id=f"scene_{uuid4().hex[:12]}",
                    task_id=task.id,
                    sequence_index=index,
                    narration_text=shot.action,
                    visual_prompt=visual_prompt,
                    duration_seconds=shot.duration_hint,
                    layout_params={"input_source": "drama_projection"},
                    visual_role="concept",
                    claim_refs=[],
                    source_refs=[],
                    production_metadata={
                        "execution_projection": "drama_shot",
                        "drama_shot_id": shot.id,
                        "camera": shot.camera,
                        "framing": shot.framing,
                        "movement": shot.movement,
                        "continuity_data": shot.continuity_data,
                        "drama_resource_ids": resource_ids,
                    },
                )
            )
        await self.session.flush()

    async def _drama_visual_prompt(self, task: TaskModel, shot: DramaTaskShotModel) -> tuple[str, dict[str, list[str]]]:
        """Anchor generated drama visuals to the approved continuity library.

        Text-to-image providers receive the approved descriptions even when the
        project has no uploaded reference images.  Exact resource names are
        matched first; locations also accept a meaningful suffix such as
        ``古寺`` for ``荒山古寺``.
        """
        source = "\n".join(
            value for value in (shot.visual_prompt, shot.action) if isinstance(value, str)
        )
        characters, locations, props = await self._drama_resources(task.project_id)
        def mentioned(name: str) -> bool:
            return name in source or (len(name) >= 3 and (name[:2] in source or name[-2:] in source))

        selected_characters = [item for item in characters if mentioned(item.name)]
        selected_props = [item for item in props if mentioned(item.name)]
        selected_location = next(
            (
                item
                for item in locations
                if mentioned(item.name)
            ),
            None,
        )
        lines = [source.strip() or "短剧叙事镜头"]
        if selected_characters:
            lines.append(
                "人物设定（画面必须呈现）："
                + "；".join(f"{item.name}：{item.description}" for item in selected_characters)
            )
        if selected_location is not None:
            lines.append(
                f"地点设定（画面必须呈现）：{selected_location.name}：{selected_location.visual_description}"
            )
        if selected_props:
            lines.append(
                "关键道具（画面必须呈现）："
                + "；".join(f"{item.name}：{item.description}" for item in selected_props)
            )
        lines.append(
            "这是动态短剧镜头：人物必须有符合镜头运动的自然动作、表情和视线变化，"
            "保持人物身份、服装、地点与道具外观连续；不要用静态肖像、幻灯片或纯文字卡片替代画面。"
        )
        return "\n".join(lines), {
            "character_ids": [item.id for item in selected_characters],
            "location_ids": [selected_location.id] if selected_location is not None else [],
            "prop_ids": [item.id for item in selected_props],
        }

    async def _drama_resources(self, project_id: str):
        characters = list(
            (await self.session.scalars(
                select(DramaCharacterModel).where(
                    DramaCharacterModel.project_id == project_id,
                    DramaCharacterModel.approval_status == "approved",
                )
            )).all()
        )
        locations = list(
            (await self.session.scalars(
                select(DramaLocationModel).where(
                    DramaLocationModel.project_id == project_id,
                    DramaLocationModel.approval_status == "approved",
                )
            )).all()
        )
        props = list(
            (await self.session.scalars(
                select(DramaPropModel).where(
                    DramaPropModel.project_id == project_id,
                    DramaPropModel.approval_status == "approved",
                )
            )).all()
        )
        return characters, locations, props

    async def _backfill_automated_drama_storyboard(self, task: TaskModel) -> None:
        """Repair legacy AI-created episode Tasks lacking Scene/Shot rows.

        Manual Drama Tasks remain subject to the normal storyboard gate.  Only
        a task that can be matched to an approved season episode is backfilled.
        """
        detail = await self.session.get(DramaTaskEpisodeModel, task.id)
        if detail is None:
            return
        episode = await self.session.scalar(
            select(DramaSeasonEpisodeModel)
            .join(
                DramaSeasonPlanModel,
                DramaSeasonPlanModel.id == DramaSeasonEpisodeModel.season_plan_id,
            )
            .where(
                DramaSeasonPlanModel.project_id == task.project_id,
                DramaSeasonEpisodeModel.episode_number == detail.episode_number,
                DramaSeasonEpisodeModel.status == "approved",
            )
            .order_by(DramaSeasonEpisodeModel.updated_at.desc())
            .limit(1)
        )
        if episode is None:
            return
        # Import lazily to avoid making the generic job service depend on the
        # season automation module during application startup.
        from src.services.drama_script_service import DramaScriptService

        await DramaScriptService(self.session).ensure_task_storyboard(task.id, episode)

    async def retry(self, job_id: str) -> WorkflowJobModel:
        source = await self.session.get(WorkflowJobModel, job_id)
        if source is None:
            raise NotFoundException("WorkflowJob", job_id)
        if source.job_type != "full_pipeline":
            raise ValidationException("该 WorkflowJob 不是生产 Job。")
        if source.status not in {"failed", "cancelled"}:
            raise ValidationException("只有失败或取消的 WorkflowJob 可以重试。")

        # An older browser can still invoke the legacy retry endpoint.  Do not
        # replay a snapshot that used a project template since replaced by the
        # user: create() freezes the current template into a new snapshot.
        task = await self.session.get(TaskModel, source.task_id)
        snapshot = (
            await self.session.get(
                ProductionContextSnapshotModel, source.production_context_snapshot_id
            )
            if source.production_context_snapshot_id
            else None
        )
        has_stale_inputs = bool(
            await self.session.scalar(
                select(WorkflowStepRunModel.id)
                .where(
                    WorkflowStepRunModel.task_id == source.task_id,
                    WorkflowStepRunModel.validity == "stale",
                )
                .limit(1)
            )
        )
        # A generic "continue failed node" request should be just as
        # cost-safe as the per-shot retry control.  When there is a single
        # failed visual unit and the provider policy has since been made
        # cheaper, delegate to retry_scene() so successful clips are reused
        # and only that unit is submitted under a fresh snapshot.
        failed_asset_unit = await self.session.scalar(
            select(WorkflowStepRunModel.unit_key)
            .where(
                WorkflowStepRunModel.job_id == source.id,
                WorkflowStepRunModel.step_key == "assets",
                WorkflowStepRunModel.status == "failed",
                WorkflowStepRunModel.unit_key.is_not(None),
            )
            .order_by(WorkflowStepRunModel.completed_at.desc())
            .limit(1)
        )
        if (
            task is not None
            and snapshot is not None
            and failed_asset_unit
            and await self._cost_policy_changed(task.id, snapshot)
        ):
            return await self.retry_scene(task.id, failed_asset_unit)
        if task is not None and snapshot is not None and (
            self._template_changed(task, snapshot) or has_stale_inputs
        ):
            refreshed = await self.create(task.id)
            refreshed.params = {
                "retry_of_job_id": source.id,
                "retry_mode": (
                    "refresh_stale_production_inputs"
                    if has_stale_inputs
                    else "refresh_current_project_template"
                ),
            }
            await self.session.commit()
            await self.session.refresh(refreshed)
            return refreshed

        retry = WorkflowJobModel(
            id=f"job_{uuid4().hex[:12]}",
            task_id=source.task_id,
            production_context_snapshot_id=source.production_context_snapshot_id,
            job_type=source.job_type,
            status="queued",
            current_stage="queued",
            progress=0,
            params={**(source.params or {}), "retry_of_job_id": source.id},
            checkpoint=dict(source.checkpoint or {}),
            retry_count=source.retry_count + 1,
            max_retries=source.max_retries,
            available_at=_now(),
        )
        self.session.add(retry)
        task = task or await self.session.get(TaskModel, source.task_id)
        task.production_status = "queued"
        await self.session.commit()
        await self.session.refresh(retry)
        return retry

    @staticmethod
    def _template_changed(task: TaskModel, snapshot: ProductionContextSnapshotModel) -> bool:
        previous = (snapshot.context_payload.get("task") or {}).get("generation_settings") or {}
        current_template = task.project.template
        if current_template is None:
            return False
        return previous.get("template_id") != current_template.template_id or (
            previous.get("template_version") != current_template.template_version
        )

    async def retry_scene(self, task_id: str, scene_id: str) -> WorkflowJobModel:
        scene = await self.session.get(SceneModel, scene_id)
        if scene is None or scene.task_id != task_id:
            raise NotFoundException("Scene", scene_id)
        active = await self.session.scalar(
            select(WorkflowJobModel.id).where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.status.in_(["queued", "running", "retrying"]),
            )
        )
        if active:
            raise ValidationException("Task 已有未完成的 WorkflowJob。")
        source = await self.session.scalar(
            select(WorkflowJobModel)
            .where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.production_context_snapshot_id.is_not(None),
            )
            .order_by(WorkflowJobModel.created_at.desc())
            .limit(1)
        )
        if source is None:
            raise ValidationException("请先创建一次完整生产 Job，才能按原快照重试单镜。")
        # A skipped scene remains recoverable: an explicit single-scene retry
        # puts it back into the production timeline before submitting media.
        scene_metadata = dict(scene.production_metadata or {})
        scene_metadata.pop("production_skip", None)
        scene.production_metadata = scene_metadata

        source_snapshot = await self.session.get(
            ProductionContextSnapshotModel, source.production_context_snapshot_id
        )
        if source_snapshot is not None and await self._cost_policy_changed(task_id, source_snapshot):
            # Cost policy changed after the original Job (for example 2.0/720p
            # became Mini/480p).  Freeze a new snapshot, force only the failed
            # scene's assets, and adopt every usable earlier video.  This lets
            # the Job carry on through voice/composition without re-billing
            # completed dynamic clips.
            refreshed = await self.create(task_id)
            refreshed.params = {
                "retry_of_job_id": source.id,
                "retry_mode": "refresh_cost_optimized_scene",
                "force_step": "assets",
                "force_unit": scene_id,
                "reuse_existing_media": True,
            }
            await self.session.commit()
            await self.session.refresh(refreshed)
            return refreshed
        retry = WorkflowJobModel(
            id=f"job_{uuid4().hex[:12]}",
            task_id=task_id,
            production_context_snapshot_id=source.production_context_snapshot_id,
            job_type="full_pipeline",
            status="queued",
            current_stage="queued",
            progress=0,
            params={
                "retry_of_job_id": source.id,
                "single_step": "assets",
                "single_unit": scene_id,
                "force_unit": scene_id,
            },
            checkpoint={},
            retry_count=source.retry_count + 1,
            max_retries=source.max_retries,
            available_at=_now(),
        )
        self.session.add(retry)
        task = await self.session.get(TaskModel, task_id)
        task.production_status = "queued"
        await self.session.commit()
        await self.session.refresh(retry)
        return retry

    async def _cost_policy_changed(
        self, task_id: str, snapshot: ProductionContextSnapshotModel
    ) -> bool:
        """Whether a retry should use the current lower-cost video policy."""
        task = await self.session.get(TaskModel, task_id)
        if task is None:
            return False
        previous_task = (snapshot.context_payload or {}).get("task") or {}
        previous_settings = previous_task.get("generation_settings") or {}
        current_cap = (task.generation_settings or {}).get("video_max_duration_seconds")
        if previous_settings.get("video_max_duration_seconds") != current_cap:
            return True
        previous_video = ((snapshot.context_payload or {}).get("providers") or {}).get("video") or {}
        current_video = (await ProviderManager(self.session).capture_snapshot()).get("video") or {}
        return (
            previous_video.get("id") != current_video.get("id")
            or (previous_video.get("config") or {}).get("model")
            != (current_video.get("config") or {}).get("model")
            or (previous_video.get("config") or {}).get("resolution")
            != (current_video.get("config") or {}).get("resolution")
        )

    async def skip_failed_scene(self, task_id: str, scene_id: str) -> WorkflowJobModel:
        """Exclude one failed scene and continue with the remaining timeline.

        Skipping is explicit and persisted on the Scene.  It never replaces the
        missing dynamic clip with a still image or an unrelated old asset.
        """
        scene = await self.session.get(SceneModel, scene_id)
        if scene is None or scene.task_id != task_id:
            raise NotFoundException("Scene", scene_id)
        active = await self.session.scalar(
            select(WorkflowJobModel.id).where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.status.in_(["queued", "running", "retrying"]),
            )
        )
        if active:
            raise ValidationException("Task 已有未完成的 WorkflowJob。")
        source = await self.session.scalar(
            select(WorkflowJobModel)
            .where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.production_context_snapshot_id.is_not(None),
            )
            .order_by(WorkflowJobModel.created_at.desc())
            .limit(1)
        )
        if source is None:
            raise ValidationException("请先创建一次完整生产 Job，才能跳过失败分镜。")
        scene_metadata = dict(scene.production_metadata or {})
        scene_metadata["production_skip"] = {
            "reason": "user_skipped_failed_scene",
            "skipped_at": _now().isoformat(),
            "source_job_id": source.id,
        }
        scene.production_metadata = scene_metadata
        retry = WorkflowJobModel(
            id=f"job_{uuid4().hex[:12]}",
            task_id=task_id,
            production_context_snapshot_id=source.production_context_snapshot_id,
            job_type="full_pipeline",
            status="queued",
            current_stage="queued",
            progress=0,
            params={
                "retry_of_job_id": source.id,
                "retry_mode": "skip_failed_scene",
                "skipped_scene_id": scene_id,
            },
            checkpoint={},
            retry_count=source.retry_count + 1,
            max_retries=source.max_retries,
            available_at=_now(),
        )
        self.session.add(retry)
        task = await self.session.get(TaskModel, task_id)
        task.production_status = "queued"
        await self.session.commit()
        await self.session.refresh(retry)
        return retry
