from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy import inspect, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import get_project_service, get_task_service, get_template_service
from src.core.database import get_db
from src.core.exceptions import ConflictException, NotFoundException, ValidationException
from src.domain.enums import AssetType
from src.models.asset import AssetModel
from src.models.drama import DramaCharacterModel, DramaLocationModel, DramaPropModel
from src.models.drama_asset_candidate import DramaAssetCandidateModel
from src.models.drama_season import (
    DramaContinuityExceptionModel,
    DramaSeasonEpisodeModel,
    DramaSeasonEpisodeRevisionModel,
    DramaSeasonPlanModel,
    DramaSeasonScriptRunModel,
)
from src.models.product import ProductAssetModel, ProductModel
from src.models.project import ProjectAssetBindingModel, ProjectModel
from src.models.task import TaskModel
from src.models.task_detail import (
    DramaTaskDialogueLineModel,
    DramaTaskEpisodeModel,
    DramaTaskSceneModel,
    DramaTaskShotModel,
)
from src.models.workflow import WorkflowJobModel
from src.schemas.asset import AssetResponse
from src.schemas.common import APIResponse
from src.schemas.drama import (
    DramaAssetCandidateResponse,
    DramaAssetCandidateSaveResponse,
    DramaCharacterCreate,
    DramaCharacterResponse,
    DramaCharacterUpdate,
    DramaContinuityExceptionCreate,
    DramaContinuityExceptionResponse,
    DramaEpisodeImpactResponse,
    DramaEpisodeRegenerateRequest,
    DramaEpisodeRevisionResponse,
    DramaLocationCreate,
    DramaLocationResponse,
    DramaLocationUpdate,
    DramaPremiseDraftRequest,
    DramaPremiseDraftResponse,
    DramaProductionReadinessResponse,
    DramaPropCreate,
    DramaPropResponse,
    DramaPropUpdate,
    DramaReferenceImageGenerateRequest,
    DramaReferenceImageGenerateResult,
    DramaResourceBulkApprovalResponse,
    DramaResourceDraftRequest,
    DramaResourceDraftResponse,
    DramaSeasonEpisodeResponse,
    DramaSeasonEpisodeUpdate,
    DramaSeasonPlanActionRequest,
    DramaSeasonPlanCreate,
    DramaSeasonPlanResponse,
    DramaSeasonQualityReport,
    DramaSeasonScriptRunResponse,
)
from src.schemas.product import (
    ProductCreate,
    ProductImageGenerateRequest,
    ProductImageGenerateResult,
    ProductResponse,
    ProductUpdate,
)
from src.schemas.project import ProjectCreate, ProjectDetailResponse, ProjectResponse, ProjectUpdate
from src.schemas.task import TaskCreate, TaskResponse
from src.schemas.template import ProjectTemplateResponse, ProjectTemplateUpdate
from src.schemas.workflow import WorkflowJobResponse
from src.services.asset_service import AssetService
from src.services.drama_asset_extraction_service import DramaAssetExtractionService
from src.services.drama_episode_draft import Library, Story, confirm_library, draft_episode
from src.services.drama_script_service import DramaScriptService
from src.services.production_job_service import ProductionJobService
from src.services.project_service import ProjectService
from src.services.provider_manager import ProviderManager
from src.services.task_service import TaskService
from src.services.template_service import ProjectTemplateService

router = APIRouter(prefix="/projects", tags=["Projects"])


class ProjectAssetBindingInput(BaseModel):
    asset_id: str
    purpose: str = Field(min_length=1, max_length=40)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProductAssetInput(BaseModel):
    asset_id: str
    role: str = Field(default="gallery", min_length=1, max_length=30)
    alt_text: str = Field(default="", max_length=500)


def _columns(model):
    return {
        attribute.key: getattr(model, attribute.key)
        for attribute in inspect(model).mapper.column_attrs
    }


def _task(task):
    details = {
        "knowledge": task.knowledge_detail,
        "commerce": task.commerce_detail,
        "drama": task.drama_episode,
    }
    kind, detail = next((key, value) for key, value in details.items() if value is not None)
    return {
        **_columns(task),
        "detail": {"type": kind, **_columns(detail)},
        "scenes_count": len(task.scenes),
    }


def _project(project, include_tasks=False):
    profile = getattr(project, f"{project.mode}_profile")
    data = {**_columns(project), "profile": _columns(profile)}
    if include_tasks:
        data["tasks"] = [_task(task) for task in project.tasks]
    return data


async def _drama_project(db: AsyncSession, project_id: str) -> ProjectModel:
    project = await db.get(ProjectModel, project_id)
    if project is None:
        raise NotFoundException("Project", project_id)
    if project.mode != "drama":
        raise ValidationException("只有 Drama Project 可以管理人物、地点和道具。")
    return project


async def _owned_drama_resource(db, model, project_id: str, resource_id: str):
    resource = await db.scalar(
        select(model).where(model.id == resource_id, model.project_id == project_id)
    )
    if resource is None:
        raise NotFoundException(model.__name__.removesuffix("Model"), resource_id)
    return resource


async def _update_drama_resource(db, resource, payload):
    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(resource, key, value)
    resource.approval_status = "draft"
    await db.commit()
    await db.refresh(resource)
    return resource


async def _approve_drama_resource(db, resource):
    resource.approval_status = "approved"
    candidates = await db.scalars(
        select(DramaAssetCandidateModel).where(
            DramaAssetCandidateModel.linked_resource_id == resource.id,
            DramaAssetCandidateModel.status != "protected",
        )
    )
    for candidate in candidates:
        candidate.status = "approved"
    await db.commit()
    await db.refresh(resource)
    return resource


@router.post(
    "/{project_id}/resources/approve-all",
    response_model=APIResponse[DramaResourceBulkApprovalResponse],
)
async def approve_all_drama_resources(project_id: str, db: AsyncSession = Depends(get_db)):
    """Approve every currently pending continuity resource as one atomic action."""

    await _drama_project(db, project_id)
    resources = []
    for model in (DramaCharacterModel, DramaLocationModel, DramaPropModel):
        rows = await db.scalars(
            select(model).where(
                model.project_id == project_id,
                model.approval_status != "approved",
            )
        )
        resources.extend(rows)

    resource_ids = [resource.id for resource in resources]
    if resource_ids:
        for resource in resources:
            resource.approval_status = "approved"
        candidates = await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.linked_resource_id.in_(resource_ids),
                DramaAssetCandidateModel.status != "protected",
            )
        )
        for candidate in candidates:
            candidate.status = "approved"
        await db.commit()

    return APIResponse(
        data=DramaResourceBulkApprovalResponse(
            approved_count=len(resource_ids), resource_ids=resource_ids
        )
    )


def _drama_reference_prompt(kind: str, resource: Any) -> str:
    """Create a single-subject prompt that can anchor later I2V shots."""
    if kind == "character":
        details = "\n".join(
            value
            for value in (
                str(resource.description or "").strip(),
                str((resource.appearance_rules or {}).get("notes") or "").strip(),
                str((resource.wardrobe_rules or {}).get("notes") or "").strip(),
            )
            if value
        )[:5000]
        return (
            f"为短剧角色“{resource.name}”生成一张写实电影级人物设定参考图。\n{details}\n"
            "单人全身或三分之二身，正面略偏三分之四角度，清晰自然光，真实皮肤与服装质感；"
            "固定年龄、五官、发型、体态和显著特征。无文字、无水印、无拼图、无其他人物。"
        )
    if kind == "location":
        details = "\n".join(
            value
            for value in (
                str(resource.visual_description or "").strip(),
                str((resource.continuity_data or {}).get("notes") or "").strip(),
            )
            if value
        )[:5000]
        return (
            f"为短剧地点“{resource.name}”生成一张写实电影级场景设定参考图。\n{details}\n"
            "广角环境镜头，保留可重复识别的建筑、布局、材质、光线和道具位置；"
            "无人或极少远景路人，无文字、无水印、无拼图。"
        )
    details = "\n".join(
        value
        for value in (
            str(resource.description or "").strip(),
            str((resource.continuity_data or {}).get("notes") or "").strip(),
        )
        if value
    )[:5000]
    return (
        f"为短剧道具“{resource.name}”生成一张写实电影级道具设定参考图。\n{details}\n"
        "单个道具主体清晰完整，真实材质和比例，可重复识别；中性背景，无人物、无文字、无水印、无拼图。"
    )


def _reference_asset_id(kind: str, resource: Any) -> str | None:
    data = resource.appearance_rules if kind == "character" else resource.continuity_data
    value = (data or {}).get("reference_asset_id")
    return str(value).strip() if value else None


def _bind_generated_reference(kind: str, resource: Any, asset_id: str) -> None:
    if kind == "character":
        resource.appearance_rules = {**(resource.appearance_rules or {}), "reference_asset_id": asset_id}
    else:
        resource.continuity_data = {**(resource.continuity_data or {}), "reference_asset_id": asset_id}
    # A new visual candidate must be reviewed before entering a Job snapshot.
    resource.approval_status = "pending"


@router.post(
    "/{project_id}/resources/generate-reference-images",
    response_model=APIResponse[list[DramaReferenceImageGenerateResult]],
)
async def generate_drama_reference_images(
    project_id: str,
    payload: DramaReferenceImageGenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate image candidates and return changed resources to pending approval."""
    project = await _drama_project(db, project_id)
    selected = {item for item in payload.resource_ids if item}
    rows: list[tuple[str, Any]] = []
    for kind, model in (
        ("character", DramaCharacterModel),
        ("location", DramaLocationModel),
        ("prop", DramaPropModel),
    ):
        resources = list(
            (await db.scalars(select(model).where(model.project_id == project_id))).all()
        )
        rows.extend((kind, item) for item in resources if not selected or item.id in selected)
    if selected:
        missing = sorted(selected - {item.id for _, item in rows})
        if missing:
            raise ValidationException("以下连续性资源不属于当前项目：" + "、".join(missing))
    if not rows:
        raise ValidationException("没有可生成参考图的连续性资源。")

    provider = await ProviderManager(db).get_image() if payload.provider == "configured" else None
    assets = AssetService(db)
    results: list[DramaReferenceImageGenerateResult] = []
    for kind, resource in rows:
        if _reference_asset_id(kind, resource) and not payload.overwrite:
            results.append(DramaReferenceImageGenerateResult(
                resource_id=resource.id, kind=kind, name=resource.name, status="skipped"
            ))
            continue
        try:
            if payload.provider == "codex":
                from src.providers.drama_reference import reference_image

                description = getattr(resource, "visual_description", "") or getattr(resource, "description", "") or ""
                generated = await reference_image(kind, resource.name, description, payload.style_preset)
            else:
                generated = await provider.generate_image(
                    prompt=_drama_reference_prompt(kind, resource),
                    aspect_ratio=project.aspect_ratio or "9:16",
                    style_preset=payload.style_preset,
                )
            extension = str(generated.format or "png").lower().lstrip(".")
            if not extension.isalnum() or len(extension) > 10:
                extension = "png"
            asset = await assets.save_asset(
                content=generated.image_bytes,
                file_name=f"reference_{kind}_{resource.id}.{extension}",
                mime_type=generated.mime_type or "image/png",
                asset_type=AssetType.IMAGE,
                project_id=project_id,
                width=generated.width,
                height=generated.height,
                metadata={
                    "source_kind": "drama_reference_candidate",
                    "provider": "codex" if payload.provider == "codex" else getattr(provider, "name", "unknown"),
                    "resource_id": resource.id,
                    "resource_kind": kind,
                    "approval_required": True,
                },
            )
            _bind_generated_reference(kind, resource, asset.id)
            results.append(DramaReferenceImageGenerateResult(
                resource_id=resource.id,
                kind=kind,
                name=resource.name,
                status="generated",
                asset_id=asset.id,
            ))
        except Exception as exc:
            results.append(DramaReferenceImageGenerateResult(
                resource_id=resource.id,
                kind=kind,
                name=resource.name,
                status="failed",
                error=str(exc)[:500],
            ))
    await db.commit()
    return APIResponse(data=results)


async def _owned_season_plan(
    db: AsyncSession, project_id: str, season_plan_id: str
) -> DramaSeasonPlanModel:
    plan = await db.scalar(
        select(DramaSeasonPlanModel).where(
            DramaSeasonPlanModel.id == season_plan_id,
            DramaSeasonPlanModel.project_id == project_id,
        )
    )
    if plan is None:
        raise NotFoundException("DramaSeasonPlan", season_plan_id)
    return plan


def _season_plan_response(plan: DramaSeasonPlanModel) -> DramaSeasonPlanResponse:
    return DramaSeasonPlanResponse.model_validate(plan)


@router.post("", response_model=APIResponse[ProjectResponse], status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate, service: ProjectService = Depends(get_project_service)
):
    return APIResponse(data=_project(await service.create_project(payload)))


@router.get("", response_model=APIResponse[list[ProjectResponse]])
async def list_projects(service: ProjectService = Depends(get_project_service)):
    return APIResponse(data=[_project(item) for item in await service.list_projects()])


@router.get("/{project_id}", response_model=APIResponse[ProjectDetailResponse])
async def get_project(project_id: str, service: ProjectService = Depends(get_project_service)):
    return APIResponse(data=_project(await service.get_project(project_id), True))


@router.patch("/{project_id}", response_model=APIResponse[ProjectResponse])
async def update_project(
    project_id: str, payload: ProjectUpdate, service: ProjectService = Depends(get_project_service)
):
    return APIResponse(data=_project(await service.update_project(project_id, payload)))


@router.delete("/{project_id}", response_model=APIResponse[bool])
async def delete_project(project_id: str, service: ProjectService = Depends(get_project_service)):
    return APIResponse(data=await service.delete_project(project_id))


@router.post(
    "/{project_id}/tasks",
    response_model=APIResponse[TaskResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_project_task(
    project_id: str, payload: TaskCreate, service: TaskService = Depends(get_task_service)
):
    return APIResponse(data=_task(await service.create_task(project_id, payload)))


@router.get("/{project_id}/tasks", response_model=APIResponse[list[TaskResponse]])
async def list_project_tasks(project_id: str, service: TaskService = Depends(get_task_service)):
    tasks = await service.list_tasks(project_id)
    latest: dict[str, WorkflowJobModel] = {}
    if tasks:
        jobs = (
            await service.session.scalars(
                select(WorkflowJobModel)
                .where(
                    WorkflowJobModel.task_id.in_([task.id for task in tasks]),
                    WorkflowJobModel.job_type == "full_pipeline",
                )
                .order_by(WorkflowJobModel.created_at.desc())
            )
        ).all()
        for job in jobs:
            latest.setdefault(job.task_id, job)
    return APIResponse(data=[{**_task(task), "latest_job": latest.get(task.id)} for task in tasks])


@router.get(
    "/{project_id}/season-plans", response_model=APIResponse[DramaSeasonPlanResponse | None]
)
async def get_drama_season_plan(project_id: str, db: AsyncSession = Depends(get_db)):
    await _drama_project(db, project_id)
    plan = await db.scalar(
        select(DramaSeasonPlanModel)
        .where(DramaSeasonPlanModel.project_id == project_id)
        .order_by(DramaSeasonPlanModel.created_at.desc())
        .limit(1)
    )
    return APIResponse(data=_season_plan_response(plan) if plan is not None else None)


@router.post(
    "/{project_id}/season-plans",
    response_model=APIResponse[DramaSeasonPlanResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_season_plan(
    project_id: str, payload: DramaSeasonPlanCreate, db: AsyncSession = Depends(get_db)
):
    project = await _drama_project(db, project_id)
    active_plan = await db.scalar(
        select(DramaSeasonPlanModel.id)
        .where(
            DramaSeasonPlanModel.project_id == project_id,
            DramaSeasonPlanModel.status != "terminated",
        )
        .limit(1)
    )
    if active_plan is not None:
        raise ConflictException("当前项目已有未终止的剧季计划，请先终止后再创建。")
    plan = DramaSeasonPlanModel(
        id=f"season_{uuid4().hex[:12]}",
        project_id=project_id,
        premise=payload.premise.strip(),
        genre=payload.genre.strip(),
        episode_count=payload.episode_count,
        episode_duration_seconds=payload.episode_duration_seconds,
        aspect_ratio=project.aspect_ratio,
    )
    plan.episodes = [
        DramaSeasonEpisodeModel(
            id=f"season_episode_{uuid4().hex[:12]}",
            episode_number=episode_number,
        )
        for episode_number in range(1, payload.episode_count + 1)
    ]
    db.add(plan)
    await db.commit()
    await db.refresh(plan, attribute_names=["episodes"])
    return APIResponse(data=_season_plan_response(plan))


@router.post(
    "/{project_id}/season-plans/premise-drafts",
    response_model=APIResponse[DramaPremiseDraftResponse],
)
async def generate_drama_premise_draft(
    project_id: str,
    payload: DramaPremiseDraftRequest,
    db: AsyncSession = Depends(get_db),
):
    """Return an editable AI premise draft without persisting a season plan."""
    await _drama_project(db, project_id)
    draft = await DramaScriptService(db).generate_premise_draft(**payload.model_dump())
    return APIResponse(data=DramaPremiseDraftResponse.model_validate(draft.model_dump()))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/actions",
    response_model=APIResponse[DramaSeasonPlanResponse],
)
async def control_drama_season_plan(
    project_id: str,
    season_plan_id: str,
    payload: DramaSeasonPlanActionRequest,
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.revision != payload.expected_revision:
        raise ConflictException("剧季计划已被更新，请刷新后重试。")

    if payload.action == "confirm_script":
        if plan.status != "draft":
            raise ConflictException("仅草稿计划可以确认进入剧本生成准备。")
        plan.status = "ready_for_script"
    elif payload.action == "pause":
        if plan.status not in {"draft", "ready_for_script"}:
            raise ConflictException("当前剧季计划不能暂停。")
        plan.paused_from_status = plan.status
        plan.status = "paused"
        task_ids = list(
            await db.scalars(
                select(DramaTaskEpisodeModel.task_id).where(
                    DramaTaskEpisodeModel.project_id == project_id,
                    DramaTaskEpisodeModel.episode_number.in_(
                        [episode.episode_number for episode in plan.episodes]
                    ),
                )
            )
        )
        if task_ids:
            await db.execute(
                update(WorkflowJobModel)
                .where(
                    WorkflowJobModel.task_id.in_(task_ids),
                    WorkflowJobModel.job_type == "full_pipeline",
                    WorkflowJobModel.status == "queued",
                )
                .values(status="cancelled", error_message="剧季暂停，等待恢复")
            )
            await db.execute(
                update(TaskModel)
                .where(TaskModel.id.in_(task_ids), TaskModel.production_status == "queued")
                .values(production_status="paused")
            )
    elif payload.action == "resume":
        if plan.status != "paused" or plan.paused_from_status is None:
            raise ConflictException("当前剧季计划不能继续。")
        plan.status = plan.paused_from_status
        plan.paused_from_status = None
    else:
        if plan.status == "terminated":
            raise ConflictException("剧季计划已经终止。")
        plan.status = "terminated"
        plan.paused_from_status = None

    plan.control_reason = payload.reason.strip()
    plan.revision += 1
    await db.commit()
    await db.refresh(plan, attribute_names=["episodes"])
    return APIResponse(data=_season_plan_response(plan))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/script-generations",
    response_model=APIResponse[DramaSeasonScriptRunResponse],
)
async def generate_drama_season_script(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    run = await DramaScriptService(db).generate(plan)
    return APIResponse(data=run)


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/automation-runs",
    response_model=APIResponse[DramaSeasonPlanResponse],
)
async def run_drama_season_automation(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    """Run script generation and continuity extraction as one resumable flow.

    No media job is created here. Pause/terminate requests are observed between
    the two external-provider stages, so completed work is retained and a
    resumed run continues at asset extraction instead of regenerating scripts.
    """
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.status == "terminated":
        raise ConflictException("剧季计划已终止，不能继续自动化工作流。")
    if plan.status == "paused":
        raise ConflictException("剧季自动化已暂停，请先继续后再运行。")
    if plan.status == "draft":
        plan.status = "ready_for_script"
        plan.revision += 1
        await db.commit()
    if plan.script_generation_status != "completed":
        await DramaScriptService(db).generate(plan)
    await db.refresh(plan, attribute_names=["episodes"])
    if plan.status != "ready_for_script":
        return APIResponse(data=_season_plan_response(plan))
    await DramaAssetExtractionService(db).extract(plan)
    await db.refresh(plan, attribute_names=["episodes"])
    return APIResponse(data=_season_plan_response(plan))


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/script-runs",
    response_model=APIResponse[list[DramaSeasonScriptRunResponse]],
)
async def list_drama_season_script_runs(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    await _owned_season_plan(db, project_id, season_plan_id)
    rows = await db.scalars(
        select(DramaSeasonScriptRunModel)
        .where(DramaSeasonScriptRunModel.season_plan_id == season_plan_id)
        .order_by(DramaSeasonScriptRunModel.created_at.desc())
    )
    return APIResponse(data=list(rows))


@router.patch(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}",
    response_model=APIResponse[DramaSeasonEpisodeResponse],
)
async def update_drama_season_episode(
    project_id: str,
    season_plan_id: str,
    episode_id: str,
    payload: DramaSeasonEpisodeUpdate,
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.status not in {"ready_for_script", "paused"}:
        raise ConflictException("当前剧季计划不能编辑分集剧本。")
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    )
    if episode is None:
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    if episode.revision != payload.expected_revision:
        raise ConflictException("分集草案已被更新，请刷新后重试。")
    db.add(
        DramaSeasonEpisodeRevisionModel(
            id=f"season_episode_revision_{uuid4().hex[:12]}",
            episode_id=episode.id,
            revision=episode.revision,
            snapshot={
                "title": episode.title,
                "synopsis": episode.synopsis,
                "core_conflict": episode.core_conflict,
                "turning_point": episode.turning_point,
                "ending_hook": episode.ending_hook,
                "opening_continuity": episode.opening_continuity,
                "scenes": episode.scenes,
                "script_text": episode.script_text,
                "status": episode.status,
            },
        )
    )
    for field, value in payload.model_dump(
        exclude={"expected_revision"}, exclude_none=True
    ).items():
        setattr(episode, field, value)
    episode.status = "draft"
    episode.revision += 1
    affected_candidates = list(
        await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.season_plan_id == season_plan_id
            )
        )
    )
    for candidate in affected_candidates:
        if episode.episode_number in candidate.episode_numbers:
            # Preserve the underlying approved resource, but require the
            # candidate-to-script association to be reviewed again.
            candidate.status = "draft"
    await db.commit()
    await db.refresh(episode)
    return APIResponse(data=episode)


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/impact",
    response_model=APIResponse[DramaEpisodeImpactResponse],
)
async def get_drama_episode_impact(
    project_id: str, season_plan_id: str, episode_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    )
    if episode is None:
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    candidates = list(
        await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.season_plan_id == season_plan_id
            )
        )
    )
    tasks = list(
        await db.scalars(
            select(DramaTaskEpisodeModel.task_id).where(
                DramaTaskEpisodeModel.project_id == project_id,
                DramaTaskEpisodeModel.episode_number == episode.episode_number,
            )
        )
    )
    return APIResponse(
        data={
            "episode_id": episode.id,
            "revision": episode.revision,
            "affected_episode_numbers": [
                item.episode_number
                for item in plan.episodes
                if item.episode_number >= episode.episode_number
            ],
            "affected_candidate_ids": [
                item.id for item in candidates if episode.episode_number in item.episode_numbers
            ],
            "affected_task_ids": tasks,
            "requires_reapproval": episode.status == "approved",
        }
    )


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/restore/{revision_id}",
    response_model=APIResponse[DramaSeasonEpisodeResponse],
)
async def restore_drama_episode_revision(
    project_id: str,
    season_plan_id: str,
    episode_id: str,
    revision_id: str,
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    )
    revision = await db.scalar(
        select(DramaSeasonEpisodeRevisionModel).where(
            DramaSeasonEpisodeRevisionModel.id == revision_id,
            DramaSeasonEpisodeRevisionModel.episode_id == episode_id,
        )
    )
    if episode is None or revision is None:
        raise NotFoundException("DramaSeasonEpisodeRevision", revision_id)
    for key, value in revision.snapshot.items():
        if key != "status":
            setattr(episode, key, value)
    episode.status = "draft"
    episode.revision += 1
    await db.commit()
    await db.refresh(episode)
    return APIResponse(data=episode)


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/revisions",
    response_model=APIResponse[list[DramaEpisodeRevisionResponse]],
)
async def list_drama_episode_revisions(
    project_id: str, season_plan_id: str, episode_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    if not await db.scalar(
        select(DramaSeasonEpisodeModel.id).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    ):
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    rows = await db.scalars(
        select(DramaSeasonEpisodeRevisionModel)
        .where(DramaSeasonEpisodeRevisionModel.episode_id == episode_id)
        .order_by(DramaSeasonEpisodeRevisionModel.created_at.desc())
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/regenerate",
    response_model=APIResponse[DramaSeasonEpisodeResponse],
)
async def mark_drama_episode_for_regeneration(
    project_id: str,
    season_plan_id: str,
    episode_id: str,
    payload: DramaEpisodeRegenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.status in {"paused", "terminated"}:
        raise ConflictException("暂停或终止的剧季不能启动重生成。")
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    )
    if episode is None:
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    if episode.revision != payload.expected_revision:
        raise ConflictException("分集草案已被更新，请刷新后重试。")
    episodes = [episode]
    if payload.scope == "affected":
        episodes = list(
            await db.scalars(
                select(DramaSeasonEpisodeModel)
                .where(
                    DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
                    DramaSeasonEpisodeModel.episode_number >= episode.episode_number,
                )
                .order_by(DramaSeasonEpisodeModel.episode_number)
            )
        )
    for item in episodes:
        db.add(
            DramaSeasonEpisodeRevisionModel(
                id=f"season_episode_revision_{uuid4().hex[:12]}",
                episode_id=item.id,
                revision=item.revision,
                snapshot={
                    "title": item.title,
                    "synopsis": item.synopsis,
                    "core_conflict": item.core_conflict,
                    "turning_point": item.turning_point,
                    "ending_hook": item.ending_hook,
                    "opening_continuity": item.opening_continuity,
                    "scenes": item.scenes,
                    "script_text": item.script_text,
                    "status": item.status,
                },
            )
        )
        item.status = "pending_regeneration"
        item.revision += 1
    await db.commit()
    service = DramaScriptService(db)
    for item in episodes:
        await service.regenerate_episode(plan, item)
    await db.refresh(episode)
    return APIResponse(data=episode)


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/approve",
    response_model=APIResponse[DramaSeasonEpisodeResponse],
)
async def approve_drama_season_episode(
    project_id: str, season_plan_id: str, episode_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == plan.id,
        )
    )
    if episode is None:
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    if not all(
        [
            episode.title,
            episode.synopsis,
            episode.core_conflict,
            episode.ending_hook,
            episode.opening_continuity if episode.episode_number > 1 else True,
            episode.script_text,
        ]
    ):
        raise ValidationException("请先补全分集剧本后再确认。")
    episode.status = "approved"
    episode.revision += 1
    await db.commit()
    await db.refresh(episode)
    return APIResponse(data=episode)


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/episodes/approve-all",
    response_model=APIResponse[DramaSeasonPlanResponse],
)
async def approve_all_drama_season_episodes(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if any(
        not all(
            [
                episode.title,
                episode.synopsis,
                episode.core_conflict,
                episode.ending_hook,
                episode.opening_continuity if episode.episode_number > 1 else True,
                episode.script_text,
            ]
        )
        for episode in plan.episodes
    ):
        raise ValidationException("请先补全所有分集剧本后再批量确认。")
    for episode in plan.episodes:
        if episode.status != "approved":
            episode.status = "approved"
            episode.revision += 1
    await db.commit()
    await db.refresh(plan, attribute_names=["episodes"])
    return APIResponse(data=_season_plan_response(plan))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/asset-extractions",
    response_model=APIResponse[list[DramaAssetCandidateResponse]],
)
async def extract_drama_assets(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    return APIResponse(data=await DramaAssetExtractionService(db).extract(plan))


@router.post("/{project_id}/episode-drafts")
async def generate_episode_draft(project_id: str, payload: Story, db: AsyncSession = Depends(get_db)):
    project = await _drama_project(db, project_id)
    return APIResponse(data=await draft_episode(db, project, payload))


@router.post("/{project_id}/episode-drafts/confirm-resources")
async def confirm_episode_resources(project_id: str, payload: Library, db: AsyncSession = Depends(get_db)):
    await _drama_project(db, project_id)
    return APIResponse(data=await confirm_library(db, project_id, payload))


@router.post(
    "/{project_id}/resource-drafts",
    response_model=APIResponse[DramaResourceDraftResponse],
)
async def generate_drama_resource_draft(
    project_id: str,
    payload: DramaResourceDraftRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate editable continuity fields; persistence remains an explicit user action."""
    await _drama_project(db, project_id)
    draft = await DramaAssetExtractionService(db).draft_resource(
        kind=payload.kind,
        name=payload.name,
        existing_description=payload.existing_description,
    )
    return APIResponse(data=DramaResourceDraftResponse.model_validate(draft.model_dump()))


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/asset-candidates",
    response_model=APIResponse[list[DramaAssetCandidateResponse]],
)
async def list_drama_asset_candidates(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    await _owned_season_plan(db, project_id, season_plan_id)
    rows = await db.scalars(
        select(DramaAssetCandidateModel)
        .where(DramaAssetCandidateModel.season_plan_id == season_plan_id)
        .order_by(DramaAssetCandidateModel.kind, DramaAssetCandidateModel.name)
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/asset-candidates/{candidate_id}/save",
    response_model=APIResponse[DramaAssetCandidateSaveResponse],
)
async def save_drama_asset_candidate(
    project_id: str,
    season_plan_id: str,
    candidate_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Save one human-reviewed AI candidate as a resource pending approval."""
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    candidate = await db.scalar(
        select(DramaAssetCandidateModel).where(
            DramaAssetCandidateModel.id == candidate_id,
            DramaAssetCandidateModel.season_plan_id == season_plan_id,
        )
    )
    if candidate is None:
        raise NotFoundException("DramaAssetCandidate", candidate_id)
    saved = await DramaAssetExtractionService(db).save_candidate_as_pending_resource(plan, candidate)
    return APIResponse(data=saved)


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/production-readiness",
    response_model=APIResponse[DramaProductionReadinessResponse],
)
async def drama_season_production_readiness(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    await _owned_season_plan(db, project_id, season_plan_id)
    rows = list(
        await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.season_plan_id == season_plan_id,
                DramaAssetCandidateModel.status.not_in(["approved", "protected"]),
            )
        )
    )
    return APIResponse(data={"ready": not rows, "blocking_candidates": rows})


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/quality-report",
    response_model=APIResponse[DramaSeasonQualityReport],
)
async def drama_season_quality_report(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    accepted_continuity = {
        item.issue_key
        for item in await db.scalars(
            select(DramaContinuityExceptionModel).where(
                DramaContinuityExceptionModel.season_plan_id == season_plan_id
            )
        )
    }
    issues = []
    for episode in plan.episodes:
        if episode.status != "approved":
            issues.append(f"第 {episode.episode_number} 集剧本未确认")
        if not all(
            [
                episode.title,
                episode.core_conflict,
                episode.ending_hook,
                episode.opening_continuity if episode.episode_number > 1 else True,
                episode.script_text,
            ]
        ):
            issues.append(f"第 {episode.episode_number} 集剧本字段不完整")
    for previous, current in zip(plan.episodes, plan.episodes[1:], strict=False):
        if not current.opening_continuity.strip() and f"continuity:{current.episode_number}" not in accepted_continuity:
            issues.append(
                f"第 {current.episode_number} 集缺少上一集结尾钩子的剧情承接"
            )
        if not current.synopsis.strip():
            issues.append(f"第 {current.episode_number} 集缺少承接梗概")
    blocked = list(
        await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.season_plan_id == season_plan_id,
                DramaAssetCandidateModel.status.not_in(["approved", "protected"]),
            )
        )
    )
    issues.extend(f"连续性资产未审批：{item.kind}/{item.name}" for item in blocked)
    task_details = {
        detail.episode_number: detail
        for detail in await db.scalars(
            select(DramaTaskEpisodeModel).where(
                DramaTaskEpisodeModel.project_id == project_id
            )
        )
    }
    for episode in plan.episodes:
        detail = task_details.get(episode.episode_number)
        if detail is None:
            issues.append(f"第 {episode.episode_number} 集尚未创建生产任务")
            continue
        task = await db.get(TaskModel, detail.task_id)
        if task is None or task.production_status != "completed":
            status_label = "缺失" if task is None else task.production_status
            issues.append(f"第 {episode.episode_number} 集生产未完成：{status_label}")
    return APIResponse(data={"ready_for_delivery": not issues, "issues": issues})


@router.get(
    "/{project_id}/season-plans/{season_plan_id}/continuity-exceptions",
    response_model=APIResponse[list[DramaContinuityExceptionResponse]],
)
async def list_drama_continuity_exceptions(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    await _owned_season_plan(db, project_id, season_plan_id)
    rows = await db.scalars(
        select(DramaContinuityExceptionModel)
        .where(DramaContinuityExceptionModel.season_plan_id == season_plan_id)
        .order_by(DramaContinuityExceptionModel.created_at.desc())
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/continuity-exceptions",
    response_model=APIResponse[DramaContinuityExceptionResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_continuity_exception(
    project_id: str,
    season_plan_id: str,
    payload: DramaContinuityExceptionCreate,
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    expected_key = f"continuity:{payload.episode_numbers[-1]}"
    if payload.issue_key != expected_key or len(payload.episode_numbers) != 1:
        raise ValidationException("连续性例外只能确认单个相邻集承接警告。")
    episode_number = payload.episode_numbers[0]
    if episode_number <= 1 or episode_number > plan.episode_count:
        raise ValidationException("例外适用集数不在当前剧季范围内。")
    row = DramaContinuityExceptionModel(
        id=f"continuity_exception_{uuid4().hex[:12]}",
        season_plan_id=season_plan_id,
        issue_key=payload.issue_key,
        reason=payload.reason.strip(),
        episode_numbers=payload.episode_numbers,
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return APIResponse(data=row)


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/production-tasks",
    response_model=APIResponse[list[TaskResponse]],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_season_production_tasks(
    project_id: str,
    season_plan_id: str,
    service: TaskService = Depends(get_task_service),
    db: AsyncSession = Depends(get_db),
):
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.status == "paused":
        raise ConflictException("剧季已暂停，不能创建生产任务。")
    candidates = list(
        await db.scalars(
            select(DramaAssetCandidateModel).where(
                DramaAssetCandidateModel.season_plan_id == season_plan_id,
                DramaAssetCandidateModel.status.not_in(["approved", "protected"]),
            )
        )
    )
    if candidates:
        raise ConflictException("连续性资产尚未审批，不能创建生产任务。")
    unapproved_episodes = [
        episode.episode_number for episode in plan.episodes if episode.status != "approved"
    ]
    if unapproved_episodes:
        raise ConflictException(
            "以下分集剧本尚未确认，不能创建生产任务："
            + "、".join(map(str, unapproved_episodes))
        )
    # Resource candidates contain the AI-recognized episode coverage.  Do not
    # attach every approved project asset to every episode: that bloats prompts
    # and makes unrelated people, places and props appear in a shot.
    script_service = DramaScriptService(db)
    tasks = []
    existing_by_episode = {
        detail.episode_number: detail.task_id
        for detail in await db.scalars(
            select(DramaTaskEpisodeModel).where(DramaTaskEpisodeModel.project_id == project_id)
        )
    }
    for episode in plan.episodes:
        if episode.status != "approved":
            continue
        if episode.episode_number in existing_by_episode:
            existing_detail = await db.get(
                DramaTaskEpisodeModel, existing_by_episode[episode.episode_number]
            )
            if existing_detail is not None:
                await script_service._initialize_episode_resource_selection(
                    existing_detail, episode
                )
            tasks.append(await service.get_task(existing_by_episode[episode.episode_number]))
            continue
        linked = await script_service._episode_resource_selection(project_id, episode)
        task = await service.create_task(
            project_id,
            TaskCreate.model_validate(
                {
                    "title": f"第 {episode.episode_number} 集 · {episode.title}",
                    "detail": {
                        "type": "drama",
                        "episode_number": episode.episode_number,
                        "synopsis": episode.synopsis,
                        "script_text": episode.script_text,
                        "continuity_data": {
                            **linked,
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
        tasks.append(await service.approve(task.id))
    await db.commit()
    return APIResponse(data=[_task(task) for task in tasks])


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/production-jobs",
    response_model=APIResponse[list[WorkflowJobResponse]],
    status_code=status.HTTP_201_CREATED,
)
async def start_drama_season_production_jobs(
    project_id: str, season_plan_id: str, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    await _owned_season_plan(db, project_id, season_plan_id)
    raise ConflictException("不支持批量启动。请由用户在目标分集上点击“生成本集”。")


@router.post(
    "/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/production-job",
    response_model=APIResponse[WorkflowJobResponse],
    status_code=status.HTTP_201_CREATED,
)
async def start_drama_episode_production_job(
    project_id: str,
    season_plan_id: str,
    episode_id: str,
    restart: bool = False,
    db: AsyncSession = Depends(get_db),
):
    """Create or return the one production job explicitly selected by the user."""
    await _drama_project(db, project_id)
    plan = await _owned_season_plan(db, project_id, season_plan_id)
    if plan.status in {"paused", "terminated"}:
        raise ConflictException("暂停或终止的剧季不能启动生产。")
    episode = await db.scalar(
        select(DramaSeasonEpisodeModel).where(
            DramaSeasonEpisodeModel.id == episode_id,
            DramaSeasonEpisodeModel.season_plan_id == season_plan_id,
        )
    )
    if episode is None:
        raise NotFoundException("DramaSeasonEpisode", episode_id)
    if episode.status != "approved":
        raise ConflictException("请先确认本集剧本后再生成。")
    detail = await db.scalar(
        select(DramaTaskEpisodeModel).where(
            DramaTaskEpisodeModel.project_id == project_id,
            DramaTaskEpisodeModel.episode_number == episode.episode_number,
        )
    )
    if detail is None:
        raise ConflictException("请先创建本集生产任务。")
    # Older automatically-created Tasks may predate Scene/Shot projection.
    # Backfill only the editable storyboard; this does not create a Job or
    # trigger any provider operation until the explicit click reaches create().
    await DramaScriptService(db).ensure_task_storyboard(detail.task_id, episode)
    latest = await db.scalar(
        select(WorkflowJobModel)
        .where(
            WorkflowJobModel.task_id == detail.task_id,
            WorkflowJobModel.job_type == "full_pipeline",
        )
        .order_by(WorkflowJobModel.created_at.desc())
        .limit(1)
    )
    if latest is not None and latest.status in {"queued", "running", "retrying"}:
        return APIResponse(data=latest)
    if latest is not None and latest.status == "completed" and not restart:
        return APIResponse(data=latest)
    return APIResponse(data=await ProductionJobService(db).create(detail.task_id))


@router.get("/{project_id}/characters", response_model=APIResponse[list[DramaCharacterResponse]])
async def list_drama_characters(project_id: str, db: AsyncSession = Depends(get_db)):
    await _drama_project(db, project_id)
    rows = await db.scalars(
        select(DramaCharacterModel)
        .where(DramaCharacterModel.project_id == project_id)
        .order_by(DramaCharacterModel.created_at, DramaCharacterModel.name)
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/characters",
    response_model=APIResponse[DramaCharacterResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_character(
    project_id: str, payload: DramaCharacterCreate, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    row = DramaCharacterModel(
        id=f"character_{uuid4().hex[:12]}", project_id=project_id, **payload.model_dump()
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return APIResponse(data=row)


@router.patch(
    "/{project_id}/characters/{resource_id}",
    response_model=APIResponse[DramaCharacterResponse],
)
async def update_drama_character(
    project_id: str,
    resource_id: str,
    payload: DramaCharacterUpdate,
    db: AsyncSession = Depends(get_db),
):
    row = await _owned_drama_resource(db, DramaCharacterModel, project_id, resource_id)
    return APIResponse(data=await _update_drama_resource(db, row, payload))


@router.post(
    "/{project_id}/characters/{resource_id}/approve",
    response_model=APIResponse[DramaCharacterResponse],
)
async def approve_drama_character(
    project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)
):
    row = await _owned_drama_resource(db, DramaCharacterModel, project_id, resource_id)
    return APIResponse(data=await _approve_drama_resource(db, row))


@router.delete("/{project_id}/characters/{resource_id}", response_model=APIResponse[bool])
async def delete_drama_character(
    project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)
):
    row = await _owned_drama_resource(db, DramaCharacterModel, project_id, resource_id)
    if await db.scalar(
        select(DramaTaskDialogueLineModel.id)
        .where(DramaTaskDialogueLineModel.character_id == resource_id)
        .limit(1)
    ):
        raise ValidationException("人物已被剧集对白引用，不能删除。")
    shots = await db.scalars(select(DramaTaskShotModel.character_ids))
    episodes = await db.scalars(
        select(DramaTaskEpisodeModel.continuity_data).where(
            DramaTaskEpisodeModel.project_id == project_id
        )
    )
    if any(resource_id in (ids or []) for ids in shots) or any(
        resource_id in (data or {}).get("character_ids", []) for data in episodes
    ):
        raise ValidationException("人物已被剧集镜头引用，不能删除。")
    await db.delete(row)
    await db.commit()
    return APIResponse(data=True)


@router.get("/{project_id}/locations", response_model=APIResponse[list[DramaLocationResponse]])
async def list_drama_locations(project_id: str, db: AsyncSession = Depends(get_db)):
    await _drama_project(db, project_id)
    rows = await db.scalars(
        select(DramaLocationModel)
        .where(DramaLocationModel.project_id == project_id)
        .order_by(DramaLocationModel.name)
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/locations",
    response_model=APIResponse[DramaLocationResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_location(
    project_id: str, payload: DramaLocationCreate, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    row = DramaLocationModel(
        id=f"location_{uuid4().hex[:12]}", project_id=project_id, **payload.model_dump()
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return APIResponse(data=row)


@router.patch(
    "/{project_id}/locations/{resource_id}",
    response_model=APIResponse[DramaLocationResponse],
)
async def update_drama_location(
    project_id: str,
    resource_id: str,
    payload: DramaLocationUpdate,
    db: AsyncSession = Depends(get_db),
):
    row = await _owned_drama_resource(db, DramaLocationModel, project_id, resource_id)
    return APIResponse(data=await _update_drama_resource(db, row, payload))


@router.post(
    "/{project_id}/locations/{resource_id}/approve",
    response_model=APIResponse[DramaLocationResponse],
)
async def approve_drama_location(
    project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)
):
    row = await _owned_drama_resource(db, DramaLocationModel, project_id, resource_id)
    return APIResponse(data=await _approve_drama_resource(db, row))


@router.delete("/{project_id}/locations/{resource_id}", response_model=APIResponse[bool])
async def delete_drama_location(
    project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)
):
    row = await _owned_drama_resource(db, DramaLocationModel, project_id, resource_id)
    in_use = await db.scalar(
        select(DramaTaskSceneModel.id)
        .outerjoin(DramaTaskShotModel, DramaTaskShotModel.scene_id == DramaTaskSceneModel.id)
        .where(
            or_(
                DramaTaskSceneModel.location_id == resource_id,
                DramaTaskShotModel.location_id == resource_id,
            )
        )
        .limit(1)
    )
    episodes = await db.scalars(
        select(DramaTaskEpisodeModel.continuity_data).where(
            DramaTaskEpisodeModel.project_id == project_id
        )
    )
    if in_use or any(resource_id in (data or {}).get("location_ids", []) for data in episodes):
        raise ValidationException("地点已被剧集场景或镜头引用，不能删除。")
    await db.delete(row)
    await db.commit()
    return APIResponse(data=True)


@router.get("/{project_id}/props", response_model=APIResponse[list[DramaPropResponse]])
async def list_drama_props(project_id: str, db: AsyncSession = Depends(get_db)):
    await _drama_project(db, project_id)
    rows = await db.scalars(
        select(DramaPropModel)
        .where(DramaPropModel.project_id == project_id)
        .order_by(DramaPropModel.name)
    )
    return APIResponse(data=list(rows))


@router.post(
    "/{project_id}/props",
    response_model=APIResponse[DramaPropResponse],
    status_code=status.HTTP_201_CREATED,
)
async def create_drama_prop(
    project_id: str, payload: DramaPropCreate, db: AsyncSession = Depends(get_db)
):
    await _drama_project(db, project_id)
    row = DramaPropModel(
        id=f"prop_{uuid4().hex[:12]}", project_id=project_id, **payload.model_dump()
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return APIResponse(data=row)


@router.patch("/{project_id}/props/{resource_id}", response_model=APIResponse[DramaPropResponse])
async def update_drama_prop(
    project_id: str,
    resource_id: str,
    payload: DramaPropUpdate,
    db: AsyncSession = Depends(get_db),
):
    row = await _owned_drama_resource(db, DramaPropModel, project_id, resource_id)
    return APIResponse(data=await _update_drama_resource(db, row, payload))


@router.post(
    "/{project_id}/props/{resource_id}/approve",
    response_model=APIResponse[DramaPropResponse],
)
async def approve_drama_prop(project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)):
    row = await _owned_drama_resource(db, DramaPropModel, project_id, resource_id)
    return APIResponse(data=await _approve_drama_resource(db, row))


@router.delete("/{project_id}/props/{resource_id}", response_model=APIResponse[bool])
async def delete_drama_prop(project_id: str, resource_id: str, db: AsyncSession = Depends(get_db)):
    row = await _owned_drama_resource(db, DramaPropModel, project_id, resource_id)
    episodes = await db.scalars(
        select(DramaTaskEpisodeModel.continuity_data).where(
            DramaTaskEpisodeModel.project_id == project_id
        )
    )
    if any(resource_id in (data or {}).get("prop_ids", []) for data in episodes):
        raise ValidationException("道具已被剧集连续性简报引用，不能删除。")
    await db.delete(row)
    await db.commit()
    return APIResponse(data=True)


@router.get("/{project_id}/template", response_model=APIResponse[ProjectTemplateResponse])
async def get_project_template(
    project_id: str,
    service: ProjectTemplateService = Depends(get_template_service),
):
    return APIResponse(data=await service.get_template_by_project(project_id))


@router.put("/{project_id}/template", response_model=APIResponse[ProjectTemplateResponse])
async def update_project_template(
    project_id: str,
    payload: ProjectTemplateUpdate,
    service: ProjectTemplateService = Depends(get_template_service),
):
    return APIResponse(data=await service.update_template(project_id, payload))


@router.get("/{project_id}/assets", response_model=APIResponse[list[dict[str, Any]]])
async def list_project_assets(
    project_id: str,
    purpose: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    if await db.get(ProjectModel, project_id) is None:
        raise NotFoundException("Project", project_id)
    statement = (
        select(ProjectAssetBindingModel, AssetModel)
        .join(AssetModel, AssetModel.id == ProjectAssetBindingModel.asset_id)
        .where(ProjectAssetBindingModel.project_id == project_id)
    )
    if purpose:
        statement = statement.where(ProjectAssetBindingModel.purpose == purpose)
    rows = (await db.execute(statement)).all()
    return APIResponse(
        data=[
            {
                "binding_id": binding.id,
                "purpose": binding.purpose,
                "metadata": binding.metadata_json,
                "asset": _columns(asset),
            }
            for binding, asset in rows
        ]
    )


@router.get("/{project_id}/bgm-candidates", response_model=APIResponse[list[dict[str, Any]]])
async def list_project_bgm_candidates(project_id: str, db: AsyncSession = Depends(get_db)):
    if await db.get(ProjectModel, project_id) is None:
        raise NotFoundException("Project", project_id)
    project_asset_ids = select(ProjectAssetBindingModel.asset_id).where(
        ProjectAssetBindingModel.project_id == project_id
    )
    rows = (
        await db.scalars(
            select(AssetModel)
            .where(
                AssetModel.asset_type.in_([AssetType.BGM.value, AssetType.AUDIO.value]),
                (AssetModel.id.in_(project_asset_ids))
                | (AssetModel.metadata_json["scope"].as_string() == "system"),
            )
            .order_by(AssetModel.created_at.desc())
        )
    ).all()
    return APIResponse(data=[_columns(asset) for asset in rows])


@router.post("/{project_id}/assets", response_model=APIResponse[dict[str, Any]], status_code=201)
async def bind_project_asset(
    project_id: str,
    payload: ProjectAssetBindingInput,
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(ProjectModel, project_id)
    asset = await db.get(AssetModel, payload.asset_id)
    if project is None:
        raise NotFoundException("Project", project_id)
    if asset is None:
        raise NotFoundException("Asset", payload.asset_id)
    foreign_binding = await db.scalar(
        select(ProjectAssetBindingModel.id).where(
            ProjectAssetBindingModel.asset_id == asset.id,
            ProjectAssetBindingModel.project_id != project_id,
        )
    )
    if foreign_binding and (asset.metadata_json or {}).get("scope") != "system":
        raise ValidationException("不能绑定其他 Project 的素材。")
    if payload.purpose == "bgm" and asset.asset_type not in {
        AssetType.BGM.value,
        AssetType.AUDIO.value,
    }:
        raise ValidationException("BGM 绑定只能使用音频素材。")
    binding = ProjectAssetBindingModel(
        id=f"binding_{uuid4().hex[:12]}",
        project_id=project_id,
        asset_id=asset.id,
        purpose=payload.purpose,
        metadata_json=payload.metadata,
    )
    db.add(binding)
    await db.commit()
    return APIResponse(
        data={
            "binding_id": binding.id,
            "purpose": binding.purpose,
            "metadata": binding.metadata_json,
            "asset": _columns(asset),
        }
    )


@router.delete("/{project_id}/assets/{binding_id}", response_model=APIResponse[bool])
async def unbind_project_asset(
    project_id: str,
    binding_id: str,
    db: AsyncSession = Depends(get_db),
):
    binding = await db.get(ProjectAssetBindingModel, binding_id)
    if binding is None or binding.project_id != project_id:
        raise NotFoundException("ProjectAssetBinding", binding_id)
    await db.delete(binding)
    await db.commit()
    return APIResponse(data=True)


@router.get("/{project_id}/product", response_model=APIResponse[ProductResponse])
async def get_project_product(project_id: str, db: AsyncSession = Depends(get_db)):
    product = await db.scalar(select(ProductModel).where(ProductModel.project_id == project_id))
    if product is None:
        raise NotFoundException("Product", project_id)
    return APIResponse(data=product)


@router.put("/{project_id}/product", response_model=APIResponse[ProductResponse])
async def put_project_product(
    project_id: str,
    payload: ProductCreate,
    db: AsyncSession = Depends(get_db),
):
    project = await db.get(ProjectModel, project_id)
    if project is None:
        raise NotFoundException("Project", project_id)
    if project.mode != "commerce":
        raise ValidationException("只有 Commerce Project 可以配置主商品。")
    product = await db.scalar(select(ProductModel).where(ProductModel.project_id == project_id))
    values = payload.model_dump(exclude={"name", "selling_points"})
    if product is None:
        product = ProductModel(id=f"product_{uuid4().hex[:12]}", project_id=project_id, **values)
        db.add(product)
    else:
        for key, value in values.items():
            setattr(product, key, value)
    await db.commit()
    await db.refresh(product)
    return APIResponse(data=product)


@router.patch("/{project_id}/product", response_model=APIResponse[ProductResponse])
async def patch_project_product(
    project_id: str,
    payload: ProductUpdate,
    db: AsyncSession = Depends(get_db),
):
    product = await db.scalar(select(ProductModel).where(ProductModel.project_id == project_id))
    if product is None:
        raise NotFoundException("Product", project_id)
    for key, value in payload.model_dump(exclude_unset=True, exclude={"selling_points"}).items():
        setattr(product, key, value)
    await db.commit()
    return APIResponse(data=product)


def _commerce_image_prompt(
    product: ProductModel, *, kind: str, sequence_index: int
) -> str:
    """Build a factual commercial-image prompt without inventing claims."""
    facts = []
    if product.brand:
        facts.append(f"品牌：{product.brand}")
    if product.description:
        facts.append(f"商品描述：{product.description}")
    if product.specifications:
        facts.append(f"规格：{product.specifications}")
    for item in (product.truth_sheet or {}).get("facts", []):
        if isinstance(item, dict) and item.get("user_confirmed"):
            facts.append(f"{item.get('field', '商品事实')}：{item.get('value', '')}")
    factual_context = "；".join(str(item) for item in facts if str(item).strip())
    if kind == "main":
        composition = (
            "电商商品主图：单个商品居中完整展示，干净纯色或浅色背景，"
            "清晰边缘与真实棚拍光线，画面不含人物、不含价格、促销文案、水印、Logo 重绘或额外商品。"
        )
    else:
        variants = (
            "使用场景中完整展示商品，突出真实使用关系",
            "商品关键材质和结构细节的近景，保持完整可辨识",
            "商品与适度布景的生活方式展示，主体始终清晰可见",
            "商品功能相关的干净场景展示，不加入无法证实的效果",
        )
        composition = (
            f"电商详情图第 {sequence_index + 1} 张：{variants[sequence_index % len(variants)]}；"
            "画面不含价格、促销文案、水印或虚构认证标识。"
        )
    return (
        f"商品名称：{product.title}。{factual_context}\n{composition}\n"
        "必须保持商品名称所对应的品类、外观、颜色、包装与规格一致；"
        "这是一张需要人工确认的 AI 商品商业图，不要编造商品功能或参数。"
    )


@router.post(
    "/{project_id}/product/generate-images",
    response_model=APIResponse[list[ProductImageGenerateResult]],
)
async def generate_product_images(
    project_id: str,
    payload: ProductImageGenerateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Generate commerce imagery only after an explicit editor action.

    Provider retries are deliberately disabled: each image call is billable.
    Successful images survive a later batch failure and are bound to the
    product as auditable assets.
    """
    project = await db.get(ProjectModel, project_id)
    if project is None:
        raise NotFoundException("Project", project_id)
    if project.mode != "commerce":
        raise ValidationException("只有 Commerce Project 可以生成商品主图和详情图。")
    product = await db.scalar(select(ProductModel).where(ProductModel.project_id == project_id))
    if product is None or not product.title.strip():
        raise ValidationException("请先保存主商品名称与描述，再生成商品图片。")

    provider = await ProviderManager(db).get_image()
    assets = AssetService(db)
    role = "main_image" if payload.kind == "main" else "detail_image"
    results: list[ProductImageGenerateResult] = []
    for index in range(payload.count):
        try:
            generated = await provider.generate_image(
                prompt=_commerce_image_prompt(product, kind=payload.kind, sequence_index=index),
                aspect_ratio="1:1",
                width=1024,
                height=1024,
            )
            extension = str(generated.format or "png").lower().lstrip(".")
            if not extension.isalnum() or len(extension) > 10:
                extension = "png"
            asset = await assets.save_asset(
                content=generated.image_bytes,
                file_name=f"product_{payload.kind}_{product.id}_{uuid4().hex[:6]}.{extension}",
                mime_type=generated.mime_type or "image/png",
                asset_type=AssetType.IMAGE,
                project_id=project_id,
                width=generated.width,
                height=generated.height,
                metadata={
                    "source_kind": "commerce_generated_image",
                    "provider": getattr(provider, "name", "unknown"),
                    "product_id": product.id,
                    "role": role,
                    "prompt_kind": payload.kind,
                    "approval_required": True,
                },
            )
            asset_response = AssetResponse(
                id=asset.id,
                project_id=project_id,
                asset_type=AssetType.IMAGE,
                file_name=asset.file_name,
                file_path=asset.file_path,
                mime_type=asset.mime_type,
                file_size_bytes=asset.file_size_bytes,
                duration_seconds=asset.duration_seconds,
                width=asset.width,
                height=asset.height,
                metadata_json=asset.metadata_json,
                created_at=asset.created_at,
            )
            db.add(ProductAssetModel(
                id=f"product_asset_{uuid4().hex[:12]}",
                product_id=product.id,
                asset_id=asset.id,
                asset_type=AssetType.IMAGE.value,
                role=role,
                source_kind="generated",
                alt_text=f"{product.title} {'主图' if role == 'main_image' else '详情图'}",
                sort_order=len(product.assets) + index,
                metadata_json={"approval_required": True, "prompt_kind": payload.kind},
            ))
            await db.commit()
            results.append(
                ProductImageGenerateResult(
                    role=role, status="generated", asset=asset_response
                )
            )
        except Exception as exc:
            await db.rollback()
            results.append(ProductImageGenerateResult(role=role, status="failed", error=str(exc)))
    return APIResponse(data=results)


@router.post(
    "/{project_id}/product/assets", response_model=APIResponse[dict[str, Any]], status_code=201
)
async def add_project_product_asset(
    project_id: str,
    payload: ProductAssetInput,
    db: AsyncSession = Depends(get_db),
):
    product = await db.scalar(select(ProductModel).where(ProductModel.project_id == project_id))
    asset = await db.get(AssetModel, payload.asset_id)
    bound = await db.scalar(
        select(ProjectAssetBindingModel.id).where(
            ProjectAssetBindingModel.project_id == project_id,
            ProjectAssetBindingModel.asset_id == payload.asset_id,
        )
    )
    if product is None:
        raise NotFoundException("Product", project_id)
    if asset is None or not bound:
        raise ValidationException("商品素材必须先属于当前 Project。")
    if asset.asset_type not in {AssetType.IMAGE.value, AssetType.VIDEO.value}:
        raise ValidationException("商品素材只能使用图片或视频。")
    row = ProductAssetModel(
        id=f"product_asset_{uuid4().hex[:12]}",
        product_id=product.id,
        asset_id=asset.id,
        asset_type=asset.asset_type,
        role=payload.role,
        source_kind="upload",
        alt_text=payload.alt_text,
        sort_order=len(product.assets),
        metadata_json={},
    )
    db.add(row)
    await db.commit()
    return APIResponse(data=_columns(row))
