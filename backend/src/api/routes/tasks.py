from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.dependencies import get_scene_service, get_task_service
from src.api.routes.projects import _task
from src.core.database import get_db
from src.domain.production_recipes import recipes_for_mode
from src.models.task_detail import DramaTaskSceneModel, DramaTaskShotModel
from src.models.workflow import WorkflowJobModel
from src.schemas.common import APIResponse
from src.schemas.drama import DramaStoryboardUpdate
from src.schemas.scene import SceneBatchUpdate, SceneResponse
from src.schemas.task import TaskDetailResponse, TaskResponse, TaskUpdate
from src.schemas.workflow import WorkflowJobResponse
from src.services.production_context import ProductionContextCompiler
from src.services.production_job_service import ProductionJobService
from src.services.scene_service import SceneService
from src.services.task_service import TaskService

router = APIRouter(prefix="/tasks", tags=["Tasks"])


def _task_detail(task):
    return {
        **_task(task),
        "scenes": [SceneResponse.model_validate(scene) for scene in task.scenes],
    }


@router.get("", response_model=APIResponse[list[TaskResponse]])
async def list_tasks(
    project_id: str | None = Query(None),
    editorial_status: str | None = Query(None),
    production_status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    service: TaskService = Depends(get_task_service),
):
    tasks = await service.list_tasks(
        project_id,
        editorial_status=editorial_status,
        production_status=production_status,
        limit=limit,
        offset=offset,
    )
    latest: dict[str, WorkflowJobModel] = {}
    if tasks:
        jobs = (await service.session.scalars(
            select(WorkflowJobModel)
            .where(
                WorkflowJobModel.task_id.in_([task.id for task in tasks]),
                WorkflowJobModel.job_type == "full_pipeline",
            )
            .order_by(WorkflowJobModel.created_at.desc())
        )).all()
        for job in jobs:
            latest.setdefault(job.task_id, job)
    return APIResponse(data=[{**_task(task), "latest_job": latest.get(task.id)} for task in tasks])


@router.get("/recipes", response_model=APIResponse[list[dict]])
async def list_production_recipes(mode: str = Query(...)):
    return APIResponse(
        data=[item.model_dump(mode="json") for item in recipes_for_mode(mode)]
    )


@router.put("/{task_id}/scenes", response_model=APIResponse[list[SceneResponse]])
async def replace_task_scenes(
    task_id: str,
    payload: SceneBatchUpdate,
    service: SceneService = Depends(get_scene_service),
):
    scenes = await service.replace_task_scenes(task_id, payload.scenes)
    return APIResponse(data=[SceneResponse.model_validate(scene) for scene in scenes])


def _drama_storyboard_payload(scenes: list[DramaTaskSceneModel], shots: list[DramaTaskShotModel]) -> list[dict]:
    shots_by_scene: dict[str, list[DramaTaskShotModel]] = {}
    for shot in shots:
        shots_by_scene.setdefault(shot.scene_id, []).append(shot)
    return [
        {
            "id": scene.id,
            "sequence_index": scene.sequence_index,
            "title": scene.title,
            "summary": scene.summary,
            "location_id": scene.location_id,
            "script_text": scene.script_text,
            "continuity_data": scene.continuity_data,
            "approval_status": scene.approval_status,
            "shots": [
                {
                    "id": shot.id,
                    "sequence_index": shot.sequence_index,
                    "action": shot.action,
                    "character_ids": shot.character_ids,
                    "location_id": shot.location_id,
                    "camera": shot.camera,
                    "framing": shot.framing,
                    "movement": shot.movement,
                    "duration_hint": shot.duration_hint,
                    "visual_prompt": shot.visual_prompt,
                    "continuity_data": shot.continuity_data,
                    "approval_status": shot.approval_status,
                }
                for shot in sorted(shots_by_scene.get(scene.id, []), key=lambda item: item.sequence_index)
            ],
        }
        for scene in sorted(scenes, key=lambda item: item.sequence_index)
    ]


async def _drama_storyboard(db: AsyncSession, task_id: str) -> list[dict]:
    scenes = list(
        (await db.scalars(
            select(DramaTaskSceneModel).where(DramaTaskSceneModel.task_id == task_id)
        )).all()
    )
    scene_ids = [scene.id for scene in scenes]
    shots = list(
        (await db.scalars(
            select(DramaTaskShotModel).where(DramaTaskShotModel.scene_id.in_(scene_ids))
        )).all()
    ) if scene_ids else []
    return _drama_storyboard_payload(scenes, shots)


@router.get("/{task_id}/drama-storyboard", response_model=APIResponse[list[dict]])
async def get_drama_storyboard(task_id: str, service: TaskService = Depends(get_task_service)):
    task = await service.get_task(task_id)
    if task.drama_episode is None:
        from src.core.exceptions import ValidationException
        raise ValidationException("只有 Drama Task 可以读取 Drama 分镜。")
    return APIResponse(data=await _drama_storyboard(service.session, task_id))


@router.put("/{task_id}/drama-storyboard", response_model=APIResponse[list[dict]])
async def replace_drama_storyboard(
    task_id: str,
    payload: DramaStoryboardUpdate,
    service: TaskService = Depends(get_task_service),
):
    """Atomically replace a Drama task's editable Scene/Shot draft."""
    task = await service.get_task(task_id)
    if task.drama_episode is None:
        from src.core.exceptions import ValidationException
        raise ValidationException("只有 Drama Task 可以保存 Drama 分镜。")
    existing = list(
        (await service.session.scalars(
            select(DramaTaskSceneModel).where(DramaTaskSceneModel.task_id == task_id)
        )).all()
    )
    for scene in existing:
        await service.session.delete(scene)
    await service.session.flush()
    for scene_index, scene_input in enumerate(payload.scenes):
        scene_data = scene_input.model_dump(exclude={"shots"})
        scene = DramaTaskSceneModel(
            id=f"drama_scene_{uuid4().hex[:12]}",
            task_id=task_id,
            sequence_index=scene_index,
            **scene_data,
        )
        service.session.add(scene)
        for shot_index, shot_input in enumerate(scene_input.shots):
            service.session.add(
                DramaTaskShotModel(
                    id=f"drama_shot_{uuid4().hex[:12]}",
                    scene_id=scene.id,
                    sequence_index=shot_index,
                    **shot_input.model_dump(),
                )
            )
    await service.session.commit()
    return APIResponse(data=await _drama_storyboard(service.session, task_id))


@router.post("/{task_id}/drama-storyboard/approve", response_model=APIResponse[list[dict]])
async def approve_drama_storyboard(task_id: str, service: TaskService = Depends(get_task_service)):
    task = await service.get_task(task_id)
    if task.drama_episode is None:
        from src.core.exceptions import ValidationException
        raise ValidationException("只有 Drama Task 可以审批 Drama 分镜。")
    scenes = list(
        (await service.session.scalars(
            select(DramaTaskSceneModel).where(DramaTaskSceneModel.task_id == task_id)
        )).all()
    )
    if not scenes:
        from src.core.exceptions import ValidationException
        raise ValidationException("请至少保存一个 Scene 后再审批。")
    scene_ids = [scene.id for scene in scenes]
    shots = list(
        (await service.session.scalars(
            select(DramaTaskShotModel).where(DramaTaskShotModel.scene_id.in_(scene_ids))
        )).all()
    )
    if not shots:
        from src.core.exceptions import ValidationException
        raise ValidationException("请至少保存一个 Shot 后再审批。")
    for row in [*scenes, *shots]:
        row.approval_status = "approved"
    await service.session.commit()
    return APIResponse(data=await _drama_storyboard(service.session, task_id))


@router.get("/{task_id}", response_model=APIResponse[TaskDetailResponse])
async def get_task(task_id: str, service: TaskService = Depends(get_task_service)):
    task = await service.get_task(task_id)
    return APIResponse(data=_task_detail(task))


@router.patch("/{task_id}", response_model=APIResponse[TaskDetailResponse])
async def update_task(
    task_id: str, payload: TaskUpdate, service: TaskService = Depends(get_task_service)
):
    task = await service.update_task(task_id, payload)
    return APIResponse(data=_task_detail(task))


@router.post("/{task_id}/approve", response_model=APIResponse[TaskDetailResponse])
async def approve_task(task_id: str, service: TaskService = Depends(get_task_service)):
    task = await service.approve(task_id)
    return APIResponse(data=_task_detail(task))


@router.get("/{task_id}/readiness", response_model=APIResponse[dict])
async def get_task_readiness(task_id: str, db: AsyncSession = Depends(get_db)):
    return APIResponse(data=await ProductionContextCompiler(db).readiness(task_id))


@router.delete("/{task_id}", response_model=APIResponse[bool])
async def delete_task(task_id: str, service: TaskService = Depends(get_task_service)):
    return APIResponse(data=await service.delete_task(task_id))


@router.post("/{task_id}/duplicate", response_model=APIResponse[TaskDetailResponse])
async def duplicate_task(task_id: str, service: TaskService = Depends(get_task_service)):
    task = await service.duplicate_task(task_id)
    return APIResponse(data=_task_detail(task))


@router.get("/{task_id}/jobs", response_model=APIResponse[list[WorkflowJobResponse]])
async def list_task_jobs(task_id: str, db: AsyncSession = Depends(get_db)):
    jobs = (
        await db.scalars(
            select(WorkflowJobModel)
            .where(
                WorkflowJobModel.task_id == task_id,
                WorkflowJobModel.job_type == "full_pipeline",
            )
            .order_by(WorkflowJobModel.created_at.desc())
        )
    ).all()
    return APIResponse(data=list(jobs))


@router.post("/{task_id}/jobs", response_model=APIResponse[WorkflowJobResponse])
async def produce_task(task_id: str, db: AsyncSession = Depends(get_db)):
    return APIResponse(data=await ProductionJobService(db).create(task_id))


@router.post(
    "/{task_id}/scenes/{scene_id}/retry",
    response_model=APIResponse[WorkflowJobResponse],
)
async def retry_scene_media(
    task_id: str, scene_id: str, db: AsyncSession = Depends(get_db)
):
    return APIResponse(data=await ProductionJobService(db).retry_scene(task_id, scene_id))
