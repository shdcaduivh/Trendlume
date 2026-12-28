from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ProviderException, ValidationException
from src.models.drama import DramaCharacterModel, DramaLocationModel, DramaPropModel
from src.models.drama_asset_candidate import DramaAssetCandidateModel
from src.models.drama_season import DramaSeasonPlanModel, DramaSeasonScriptRunModel
from src.models.scene import SceneModel
from src.models.task_detail import (
    DramaTaskDialogueLineModel,
    DramaTaskEpisodeModel,
    DramaTaskSceneModel,
    DramaTaskShotModel,
)
from src.schemas.task import TaskCreate
from src.services.provider_manager import ProviderManager
from src.services.task_service import TaskService
from src.services.workflow_execution import mark_steps_stale


class GeneratedDramaEpisode(BaseModel):
    episode_number: int = Field(ge=1)
    title: str = Field(min_length=1)
    synopsis: str = Field(min_length=1)
    core_conflict: str = Field(min_length=1)
    turning_point: str = Field(min_length=1)
    ending_hook: str = Field(min_length=1)
    opening_continuity: str = ""
    scenes: list[GeneratedDramaScene] = Field(min_length=1)
    script_text: str = Field(min_length=1)


class GeneratedDramaDialogueLine(BaseModel):
    speaker_name: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=2_000)
    delivery: str = Field(default="", max_length=255)
    timing_hint: str = Field(default="", max_length=120)


class GeneratedDramaScene(BaseModel):
    title: str = ""
    location: str = ""
    summary: str = ""
    action: str = ""
    visual_prompt: str = ""
    camera: str = ""
    framing: str = ""
    movement: str = ""
    duration_hint: float = Field(default=6.0, gt=0, le=600)
    dialogue_lines: list[GeneratedDramaDialogueLine] = Field(default_factory=list)


class GeneratedDramaDialogueScene(BaseModel):
    scene_index: int = Field(ge=0)
    dialogue_lines: list[GeneratedDramaDialogueLine] = Field(min_length=1, max_length=8)


class GeneratedDramaDialoguePlan(BaseModel):
    scenes: list[GeneratedDramaDialogueScene] = Field(min_length=1)


class GeneratedDramaSeason(BaseModel):
    episodes: list[GeneratedDramaEpisode]


class GeneratedDramaPremise(BaseModel):
    premise: str = Field(min_length=80, max_length=4_000)


class DramaScriptService:
    prompt_version = "drama-season-v3"
    # Curated Mandarin voices used only for an approved character that has no
    # manually selected voice.  The assignment is persisted on the character
    # resource, visible/editable in the continuity library, and never replaces
    # a creator-selected voice.
    default_drama_voice_ids = (
        "zh-CN-YunxiNeural",
        "zh-CN-XiaoxiaoNeural",
        "zh-CN-YunjianNeural",
        "zh-CN-XiaoyiNeural",
        "zh-CN-YunyangNeural",
        "zh-CN-YunxiaNeural",
    )

    def __init__(self, session: AsyncSession):
        self.session = session

    async def generate_premise_draft(
        self,
        *,
        topic: str,
        genre: str,
        episode_count: int,
        episode_duration_seconds: int,
    ) -> GeneratedDramaPremise:
        """Generate an editable story premise without creating any season data."""
        provider = await ProviderManager(self.session).get_llm()
        prompt = (
            "为一部竖屏中文短剧生成可直接用于后续分集编剧的剧情设想。\n"
            f"用户主题或灵感：{topic.strip() or '未指定，请自行选择一个有短剧张力的原创方向'}\n"
            f"题材偏好：{genre.strip() or '未指定'}\n"
            f"目标：{episode_count} 集，每集约 {episode_duration_seconds} 秒。\n"
            "用一段 180-450 字的中文说明交代主角身份与欲望、触发事件、核心阻碍/对手、"
            "递进冲突、情感关系、整体悬念与季终承诺。要便于拆分为多集并保证每集可留下钩子。"
            "不要使用已有影视或文学作品的版权角色、情节或台词；这只是人工可编辑草稿。"
        )
        return await provider.generate_structured(
            prompt,
            GeneratedDramaPremise,
            system_prompt="你是擅长高钩子、强冲突的短剧策划。只返回符合 schema 的原创中文剧情设想。",
            temperature=0.75,
        )

    async def generate(self, plan: DramaSeasonPlanModel) -> DramaSeasonScriptRunModel:
        if plan.status != "ready_for_script":
            raise ValidationException("仅已确认的剧季计划可以生成分集剧本。")
        run = DramaSeasonScriptRunModel(
            id=f"season_script_run_{uuid4().hex[:12]}",
            season_plan_id=plan.id,
            input_summary=f"{plan.episode_count} 集；题材：{plan.genre or '未指定'}；梗概：{plan.premise[:500]}",
        )
        self.session.add(run)
        plan.script_generation_status = "running"
        plan.script_generation_error = ""
        await self.session.commit()
        try:
            provider = await ProviderManager(self.session).get_llm()
            run.model_name = getattr(provider, "name", "configured-llm")
            prompt = (
                f"请为短剧生成恰好 {plan.episode_count} 集的连续分集草案。"
                f"剧情设想：{plan.premise}\n题材：{plan.genre or '通用短剧'}\n"
                "每集必须提供编号、标题、梗概、核心冲突、关键转折、结尾钩子、至少一个场景对象和完整剧本文本。"
                "每个场景必须提供 dialogue_lines，逐行填写 speaker_name、text、delivery、timing_hint；"
                "台词必须由剧中人物说出，不要用旁白、解说、叙述者或“系统”作为 speaker_name。"
                "让在场的重要人物轮流说话，通过对白推进冲突；不要把整段剧情塞给单一角色自述。"
                "从第 2 集起，必须额外提供 opening_continuity：用 1-3 句具体承接上一集 ending_hook 的事件、人物状态或悬念，"
                "并把这段承接作为 script_text 的开场，不要只复述上一集。第 1 集的 opening_continuity 说明首集如何建立核心危机。"
                "不要生成媒体任务。"
            )
            result = await provider.generate_structured(
                prompt,
                GeneratedDramaSeason,
                system_prompt="你是短剧总编剧，只返回符合 schema 的中文草案。",
                temperature=0.6,
            )
            episodes = sorted(result.episodes, key=lambda item: item.episode_number)
            if [item.episode_number for item in episodes] != list(range(1, plan.episode_count + 1)):
                raise ValidationException("模型返回的分集编号或数量不完整，请重试。")
            by_number = {episode.episode_number: episode for episode in plan.episodes}
            for item in episodes:
                episode = by_number[item.episode_number]
                if episode.status == "approved":
                    continue
                previous = by_number.get(item.episode_number - 1)
                self._normalize_opening_continuity(item, previous)
                for field in (
                    "title",
                    "synopsis",
                    "core_conflict",
                    "turning_point",
                    "ending_hook",
                    "opening_continuity",
                    "scenes",
                    "script_text",
                ):
                    value = getattr(item, field)
                    if field == "scenes":
                        value = [scene.model_dump() for scene in value]
                    setattr(episode, field, value)
                # Story input is the approval boundary for the automated
                # workflow.  A complete structured result is therefore
                # confirmed immediately; later user edits still reset it to
                # draft and require a fresh review.
                episode.status = "approved"
                episode.revision += 1
            task_count = await self._ensure_production_tasks(plan)
            run.status = "completed"
            run.prompt_version = self.prompt_version
            run.result_summary = (
                f"已自动生成并确认 {len(episodes)} 集剧本，准备 {task_count} 个生产任务。"
            )
            plan.script_generation_status = "completed"
        except Exception as exc:
            run.status = "failed"
            run.error_message = str(exc)[:2000]
            plan.script_generation_status = "failed"
            plan.script_generation_error = run.error_message
            if isinstance(exc, ValidationException):
                await self.session.commit()
                raise
            await self.session.commit()
            raise ProviderException("LLM", "分集剧本生成失败：" + run.error_message) from exc
        run.completed_at = datetime.now(UTC)
        await self.session.commit()
        return run

    async def _ensure_production_tasks(self, plan: DramaSeasonPlanModel) -> int:
        """Create approved per-episode tasks without starting media jobs."""
        existing_by_episode = {
            detail.episode_number: detail.task_id
            for detail in await self.session.scalars(
                select(DramaTaskEpisodeModel).where(
                    DramaTaskEpisodeModel.project_id == plan.project_id
                )
            )
        }
        task_service = TaskService(self.session)
        task_count = 0
        for episode in plan.episodes:
            if episode.episode_number in existing_by_episode:
                await self.ensure_task_storyboard(
                    existing_by_episode[episode.episode_number], episode
                )
                task_count += 1
                continue
            task = await task_service.create_task(
                plan.project_id,
                TaskCreate.model_validate(
                    {
                        "title": f"第 {episode.episode_number} 集 · {episode.title}",
                        "detail": {
                            "type": "drama",
                            "episode_number": episode.episode_number,
                            "synopsis": episode.synopsis,
                            "script_text": episode.script_text,
                            "continuity_data": {
                                **await self._episode_resource_selection(plan.project_id, episode),
                                "core_conflict": episode.core_conflict,
                                "opening_continuity": episode.opening_continuity,
                                "ending_hook": episode.ending_hook,
                                "auto_resource_selection_initialized": True,
                            },
                            "review_status": "approved",
                        },
                    }
                ),
            )
            await task_service.approve(task.id)
            await self.ensure_task_storyboard(task.id, episode)
            task_count += 1
        return task_count

    async def ensure_task_storyboard(self, task_id: str, episode) -> None:
        """Materialize an AI episode outline as approved, executable Drama shots.

        This is deliberately separate from media generation: it only creates the
        editable Scene/Shot plan that ProductionJobService later projects into
        runtime scenes after the user explicitly starts the episode.
        """
        # Season scripts are the source of truth for narrative fields.  Keep an
        # existing production task's editable continuity panel in sync too; this
        # does not create or start a media job.
        task_detail = await self.session.get(DramaTaskEpisodeModel, task_id)
        if task_detail is not None:
            await self._initialize_episode_resource_selection(task_detail, episode)
            continuity = dict(task_detail.continuity_data or {})
            continuity.update(
                {
                    "core_conflict": episode.core_conflict,
                    "opening_continuity": episode.opening_continuity,
                    "ending_hook": episode.ending_hook,
                }
            )
            task_detail.continuity_data = continuity

        existing_scene_ids = list(
            await self.session.scalars(
                select(DramaTaskSceneModel.id).where(DramaTaskSceneModel.task_id == task_id)
            )
        )
        if existing_scene_ids:
            existing_shot = await self.session.scalar(
                select(DramaTaskShotModel.id)
                .where(DramaTaskShotModel.scene_id.in_(existing_scene_ids))
                .limit(1)
            )
            if existing_shot is not None:
                await self._sync_task_dialogue(task_id, episode)
                return

        raw_scenes = episode.scenes if isinstance(episode.scenes, list) else []
        if not raw_scenes:
            raw_scenes = [{}]
        for scene_index, raw_scene in enumerate(raw_scenes):
            raw_scene = raw_scene if isinstance(raw_scene, dict) else {}
            summary = str(
                raw_scene.get("summary")
                or raw_scene.get("action")
                or raw_scene.get("description")
                or episode.synopsis
            ).strip()
            title = str(raw_scene.get("title") or f"场景 {scene_index + 1}").strip()
            scene = DramaTaskSceneModel(
                id=f"drama_scene_{uuid4().hex[:12]}",
                task_id=task_id,
                sequence_index=scene_index,
                title=title or f"场景 {scene_index + 1}",
                summary=summary,
                script_text=str(raw_scene.get("script_text") or episode.script_text).strip(),
                continuity_data={
                    "core_conflict": episode.core_conflict,
                    "opening_continuity": episode.opening_continuity,
                    "ending_hook": episode.ending_hook,
                },
                approval_status="approved",
            )
            self.session.add(scene)
            # Scene/Shot do not use an ORM relationship.  Flush the parent
            # before adding its child so SQLite never batches the Shot INSERT
            # ahead of the referenced Scene during automatic backfill.
            await self.session.flush()
            self.session.add(
                DramaTaskShotModel(
                    id=f"drama_shot_{uuid4().hex[:12]}",
                    scene_id=scene.id,
                    sequence_index=0,
                    action=summary or episode.script_text,
                    camera=str(raw_scene.get("camera") or "叙事推进镜头"),
                    framing=str(raw_scene.get("framing") or "中景"),
                    movement=str(raw_scene.get("movement") or "缓慢推进"),
                    duration_hint=float(raw_scene.get("duration_hint") or 6.0),
                    visual_prompt=str(raw_scene.get("visual_prompt") or summary or episode.synopsis),
                    continuity_data={
                        "core_conflict": episode.core_conflict,
                        "opening_continuity": episode.opening_continuity,
                        "ending_hook": episode.ending_hook,
                    },
                    approval_status="approved",
                )
            )
        await self.session.flush()
        await self._sync_task_dialogue(task_id, episode)
        await self.session.commit()

    async def _initialize_episode_resource_selection(self, task_detail, episode) -> None:
        """Fill episode resource chips once from AI extraction without undoing edits.

        The extraction candidate's ``episode_numbers`` is the AI's explicit
        recognition result.  Exact name matches in the generated script are a
        safe fallback for projects whose resources were created manually.
        Once initialized, the marker prevents future storyboard refreshes from
        re-selecting a resource the creator deliberately unchecked.
        """
        continuity = dict(task_detail.continuity_data or {})
        if continuity.get("auto_resource_selection_initialized"):
            return
        selected = await self._episode_resource_selection(task_detail.project_id, episode)
        for key, ids in selected.items():
            existing = continuity.get(key)
            existing_ids = existing if isinstance(existing, list) else []
            continuity[key] = list(dict.fromkeys([*existing_ids, *ids]))
        continuity["auto_resource_selection_initialized"] = True
        task_detail.continuity_data = continuity

    async def _episode_resource_selection(self, project_id: str, episode) -> dict[str, list[str]]:
        """Return approved resources that AI associated with one episode."""
        models = {
            "character": ("character_ids", DramaCharacterModel),
            "location": ("location_ids", DramaLocationModel),
            "prop": ("prop_ids", DramaPropModel),
        }
        result = {key: [] for key, _model in models.values()}
        resources_by_kind: dict[str, list] = {}
        approved_ids: set[str] = set()
        for kind, (_key, model) in models.items():
            resources = list(
                await self.session.scalars(
                    select(model).where(
                        model.project_id == project_id,
                        model.approval_status == "approved",
                    )
                )
            )
            resources_by_kind[kind] = resources
            approved_ids.update(resource.id for resource in resources)

        candidates = list(
            await self.session.scalars(
                select(DramaAssetCandidateModel).where(
                    DramaAssetCandidateModel.season_plan_id == episode.season_plan_id,
                    DramaAssetCandidateModel.status.in_(["approved", "protected"]),
                )
            )
        )
        for candidate in candidates:
            key_and_model = models.get(candidate.kind)
            if key_and_model is None or candidate.linked_resource_id not in approved_ids:
                continue
            if episode.episode_number in (candidate.episode_numbers or []):
                result[key_and_model[0]].append(candidate.linked_resource_id)

        # Candidates are the preferred AI result.  This fallback lets an
        # established manually-maintained library participate as well.
        episode_text = "\n".join(
            [
                str(episode.synopsis or ""),
                str(episode.script_text or ""),
                *[str(scene) for scene in (episode.scenes or [])],
            ]
        )
        for kind, (key, _model) in models.items():
            result[key].extend(
                resource.id
                for resource in resources_by_kind[kind]
                if resource.name and resource.name in episode_text
            )
            result[key] = list(dict.fromkeys(result[key]))
        return result

    async def _sync_task_dialogue(self, task_id: str, episode) -> None:
        """Persist generated dialogue and bind it to the current character library.

        Existing dialogue text is user-owned and remains intact.  This also
        heals older auto-generated storyboards: when their scripts contain
        ``角色名：台词`` patterns, a later production start can attach the
        matching approved character and use its configured voice.
        """
        detail = await self.session.get(DramaTaskEpisodeModel, task_id)
        if detail is None:
            return
        characters = list(
            await self.session.scalars(
                select(DramaCharacterModel).where(DramaCharacterModel.project_id == detail.project_id)
            )
        )
        character_by_name = {character.name.strip(): character for character in characters}
        scenes = list(
            await self.session.scalars(
                select(DramaTaskSceneModel)
                .where(DramaTaskSceneModel.task_id == task_id)
                .order_by(DramaTaskSceneModel.sequence_index)
            )
        )
        shots = list(
            await self.session.scalars(
                select(DramaTaskShotModel)
                .where(DramaTaskShotModel.scene_id.in_([scene.id for scene in scenes]))
                .order_by(DramaTaskShotModel.sequence_index)
            )
        ) if scenes else []
        projected_by_shot = {
            str((scene.production_metadata or {}).get("drama_shot_id")): scene
            for scene in await self.session.scalars(
                select(SceneModel).where(SceneModel.task_id == task_id)
            )
            if (scene.production_metadata or {}).get("drama_shot_id")
        }
        shots_by_scene = {shot.scene_id: shot for shot in shots}
        existing_by_shot: dict[str, list[DramaTaskDialogueLineModel]] = {}
        if shots:
            for line in await self.session.scalars(
                select(DramaTaskDialogueLineModel)
                .where(DramaTaskDialogueLineModel.shot_id.in_([shot.id for shot in shots]))
                .order_by(DramaTaskDialogueLineModel.sequence_index)
            ):
                existing_by_shot.setdefault(line.shot_id, []).append(line)

        raw_scenes = episode.scenes if isinstance(episode.scenes, list) else []
        desired_by_scene = [
            self._dialogue_from_scene(
                raw_scenes[index] if index < len(raw_scenes) and isinstance(raw_scenes[index], dict) else {},
                episode.script_text,
                character_by_name,
            )
            for index in range(len(scenes))
        ]
        # Older scripts may have neither structured dialogue nor name-prefixed
        # script lines.  Give only the characters mentioned in that episode a
        # persisted default voice before asking the LLM to turn it into dialogue.
        # This keeps production from getting stuck solely because a new resource
        # has not yet had a voice manually selected.
        if not any(desired_by_scene) and not any(existing_by_shot.values()):
            self._assign_default_voices(
                characters,
                {
                    character.name.strip()
                    for character in characters
                    if character.name.strip()
                    and character.approval_status == "approved"
                    and character.name.strip() in str(episode.script_text or "")
                },
            )
        if (
            not any(desired_by_scene)
            and not any(existing_by_shot.values())
            and any(
                character.approval_status == "approved" and character.voice_id
                for character in characters
            )
        ):
            generated = await self._generate_missing_dialogue(episode, scenes, characters)
            desired_by_scene = [generated.get(index, []) for index in range(len(scenes))]
        self._assign_default_voices(
            characters,
            {
                str(line.get("speaker_name") or "").strip()
                for desired in desired_by_scene
                for line in desired
            }
            | {
                str(line.speaker_name or "").strip()
                for lines in existing_by_shot.values()
                for line in lines
            },
        )
        for index, scene in enumerate(scenes):
            shot = shots_by_scene.get(scene.id)
            if shot is None:
                continue
            desired = desired_by_scene[index]
            existing = existing_by_shot.get(shot.id, [])
            # Earlier scene payloads used ``character``/``line`` instead of
            # ``speaker_name``/``text``.  That parser gap made every shot fall
            # back to the full episode script.  Retrying then appended the
            # same complete dialogue block once more.  Exact duplicates are
            # never a meaningful manual edit, so it is safe to replace only
            # that provably corrupt shape with the scene-local dialogue.
            signatures = [
                (
                    str(line.speaker_name or "").strip(),
                    str(line.text or "").strip(),
                    str(line.delivery or "").strip(),
                    str(line.timing_hint or "").strip(),
                )
                for line in existing
            ]
            has_duplicate_lines = len(signatures) != len(set(signatures))
            has_unbound_speakers = any(line.character_id is None for line in existing)
            if desired and (has_duplicate_lines or has_unbound_speakers):
                for line in existing:
                    await self.session.delete(line)
                projected = projected_by_shot.get(shot.id)
                if projected is not None:
                    projected.audio_asset_id = None
                    projected.rendered_segment_asset_id = None
                    projected.duration_seconds = float(shot.duration_hint or 6.0)
                    projected.layout_params = {
                        key: value
                        for key, value in (projected.layout_params or {}).items()
                        if key
                        not in {
                            "tts_provider",
                            "tts_mode",
                            "tts_declared_duration_seconds",
                            "tts_actual_duration_seconds",
                            "dialogue_timeline",
                            "dialogue_audio_asset_ids",
                            "actual_duration_seconds",
                            "duration_source",
                        }
                    }
                    await mark_steps_stale(
                        self.session,
                        task_id,
                        {"voice", "subtitles", "composition", "export"},
                        "检测到无效或重复角色对白，已按场景重建",
                        projected.id,
                    )
                await self.session.flush()
                existing = []
            for line_index, raw_line in enumerate(desired):
                character = character_by_name.get(raw_line["speaker_name"])
                if line_index < len(existing):
                    # Preserve an editor's wording; only fill an unresolved
                    # character binding now that the resource exists.
                    if existing[line_index].character_id is None and character is not None:
                        existing[line_index].character_id = character.id
                    continue
                self.session.add(
                    DramaTaskDialogueLineModel(
                        id=f"drama_dialogue_{uuid4().hex[:12]}",
                        shot_id=shot.id,
                        sequence_index=line_index,
                        character_id=character.id if character is not None else None,
                        speaker_name=raw_line["speaker_name"],
                        text=raw_line["text"],
                        delivery=raw_line["delivery"],
                        timing_hint=raw_line["timing_hint"],
                    )
                )

    def _assign_default_voices(
        self, characters: list[DramaCharacterModel], speaker_names: set[str]
    ) -> None:
        """Persist distinct default Chinese voices for unresolved spoken roles.

        The production snapshot is immutable, so this happens before readiness
        and is deliberately narrow: only approved resources named by a dialogue
        line (or a legacy script) are changed.  Creators can replace the
        auto-assigned value in the continuity library before a later run.
        """
        pending = sorted(
            (
                character
                for character in characters
                if character.approval_status == "approved"
                and character.name.strip() in speaker_names
                and not str(character.voice_id or "").strip()
            ),
            key=lambda character: (character.name.strip(), character.id),
        )
        if not pending:
            return
        used = {
            str(character.voice_id).strip()
            for character in characters
            if str(character.voice_id or "").strip()
        }
        available = [voice_id for voice_id in self.default_drama_voice_ids if voice_id not in used]
        available = available or list(self.default_drama_voice_ids)
        for index, character in enumerate(pending):
            voice_id = available[index % len(available)]
            appearance = dict(character.appearance_rules or {})
            voice_profile = dict(appearance.get("voice_profile") or {})
            voice_profile.update(
                {
                    "voice_id": voice_id,
                    "auto_assigned": True,
                }
            )
            voice_profile.setdefault("speed", 1.0)
            voice_profile.setdefault("delivery", "系统自动分配，可在资料库编辑")
            appearance["voice_profile"] = voice_profile
            character.appearance_rules = appearance
            character.voice_id = voice_id

    async def _generate_missing_dialogue(
        self,
        episode,
        scenes: list[DramaTaskSceneModel],
        characters: list[DramaCharacterModel],
    ) -> dict[int, list[dict[str, str]]]:
        """Upgrade a legacy script into per-character dialogue before production.

        This is intentionally delayed until the continuity library has approved
        characters with voices, so it cannot create unusable narrator audio or
        invent a speaker outside the user's configured cast.
        """
        available = [
            character
            for character in characters
            if character.approval_status == "approved" and character.voice_id
        ]
        if not available:
            return {}
        provider = await ProviderManager(self.session).get_llm()
        scene_context = "\n".join(
            f"场景 {index}：{scene.title}；{scene.summary or scene.script_text}"
            for index, scene in enumerate(scenes)
        )
        cast = "；".join(
            f"{character.name}（{character.description or '已配置角色'}）"
            for character in available
        )
        result = await provider.generate_structured(
            "把以下短剧旧脚本补全为逐镜角色对白。\n"
            f"本集剧本：{episode.script_text}\n"
            f"可用角色（只能从中选择 speaker_name）：{cast}\n"
            f"镜头：\n{scene_context}\n"
            "每个场景均返回至少一条对白；有多位在场角色时优先让不同角色轮流说话，"
            "用简短台词推进冲突。禁止旁白、解说、叙述者或未列出的角色名。"
            "这是生产前自动补全，会保存为可追溯的角色对白。",
            GeneratedDramaDialoguePlan,
            system_prompt="你是短剧对白编剧，只返回符合 schema 的中文角色对白。",
            temperature=0.55,
        )
        allowed = {character.name.strip() for character in available}
        by_scene: dict[int, list[dict[str, str]]] = {}
        for generated_scene in result.scenes:
            if generated_scene.scene_index >= len(scenes):
                continue
            lines = [
                {
                    "speaker_name": line.speaker_name.strip(),
                    "text": line.text.strip(),
                    "delivery": line.delivery.strip(),
                    "timing_hint": line.timing_hint.strip(),
                }
                for line in generated_scene.dialogue_lines
                if line.speaker_name.strip() in allowed and line.text.strip()
            ]
            if lines:
                by_scene[generated_scene.scene_index] = lines
        missing_indexes = [index + 1 for index in range(len(scenes)) if index not in by_scene]
        if missing_indexes:
            raise ValidationException(
                "AI 未能为以下镜头生成可用角色对白："
                + "、".join(str(index) for index in missing_indexes)
            )
        return by_scene

    @staticmethod
    def _dialogue_from_scene(
        raw_scene: dict,
        fallback_script: str,
        character_by_name: dict[str, DramaCharacterModel],
    ) -> list[dict[str, str]]:
        raw_lines = raw_scene.get("dialogue_lines") or raw_scene.get("dialogue") or []
        result: list[dict[str, str]] = []
        if isinstance(raw_lines, list):
            for line in raw_lines:
                if not isinstance(line, dict):
                    continue
                speaker = str(
                    line.get("speaker_name") or line.get("speaker") or line.get("character") or ""
                ).strip()
                text = str(line.get("text") or line.get("line") or "").strip()
                # Named roles may initially be unbound while the continuity
                # candidate is awaiting review.  Keep those lines so they can
                # be linked after approval.  Collective labels, however, do
                # not identify one stable performer and must not become an
                # independent TTS track.
                if speaker and text and not DramaScriptService._is_collective_speaker(speaker):
                    result.append({
                        "speaker_name": speaker,
                        "text": text,
                        "delivery": str(line.get("delivery") or "").strip(),
                        "timing_hint": str(line.get("timing_hint") or "").strip(),
                    })
        if result:
            return result
        # Backward-compatible extraction for older hand-written scripts.  Only
        # recognise names from the project's resource library, avoiding a
        # false narrator track from arbitrary labels.
        source = str(raw_scene.get("script_text") or fallback_script or "")
        for raw_line in source.splitlines():
            if "：" not in raw_line and ":" not in raw_line:
                continue
            speaker, text = raw_line.replace(":", "：", 1).split("：", 1)
            speaker, text = speaker.strip(" 【】[]()（） "), text.strip()
            if speaker in character_by_name and text:
                result.append({"speaker_name": speaker, "text": text, "delivery": "", "timing_hint": ""})
        return result

    @staticmethod
    def _is_collective_speaker(speaker: str) -> bool:
        """Return true for crowd labels that cannot own a character voice."""

        normalized = speaker.strip()
        return normalized in {"众人", "人群", "群众", "群演", "围观者"} or normalized.endswith("们")

    async def regenerate_episode(self, plan: DramaSeasonPlanModel, episode):
        if episode.status != "pending_regeneration":
            raise ValidationException("分集未处于待重生成状态。")
        provider = await ProviderManager(self.session).get_llm()
        previous = next(
            (item for item in plan.episodes if item.episode_number == episode.episode_number - 1),
            None,
        )
        predecessor_context = (
            "这是首集，请建立主角、世界与核心危机。"
            if previous is None
            else f"必须承接第 {previous.episode_number} 集结尾钩子：{previous.ending_hook}"
        )
        result = await provider.generate_structured(
            f"重生成短剧第 {episode.episode_number} 集。剧季设想：{plan.premise}\n"
            f"保留与已有剧季的一致性。{predecessor_context}\n"
            "返回 opening_continuity，并将其具体落实为 script_text 的开场。",
            GeneratedDramaEpisode,
            system_prompt="只返回一集完整、结构化的中文短剧草案。",
            temperature=0.6,
        )
        if result.episode_number != episode.episode_number:
            raise ValidationException("模型返回了错误的集数。")
        self._normalize_opening_continuity(result, previous)
        for field in (
            "title",
            "synopsis",
            "core_conflict",
            "turning_point",
            "ending_hook",
            "opening_continuity",
            "scenes",
            "script_text",
        ):
            value = getattr(result, field)
            if field == "scenes":
                value = [scene.model_dump() for scene in value]
            setattr(episode, field, value)
        episode.status = "draft"
        episode.revision += 1
        await self.session.commit()
        await self.session.refresh(episode)
        return episode

    @staticmethod
    def _normalize_opening_continuity(item: GeneratedDramaEpisode, previous) -> None:
        """Guarantee an auditable hook-to-opening handoff even for older LLM prompts."""
        if previous is None:
            item.opening_continuity = (
                item.opening_continuity.strip()
                or "首集开场：建立主角、世界设定与即将爆发的核心危机。"
            )
            return
        item.opening_continuity = (
            item.opening_continuity.strip()
            or f"承接第 {previous.episode_number} 集钩子“{previous.ending_hook}”：{item.synopsis.strip()}"
        )
        marker = "【承接上一集钩子】"
        if not item.script_text.lstrip().startswith(marker):
            item.script_text = f"{marker}{item.opening_continuity}\n\n{item.script_text.strip()}"
