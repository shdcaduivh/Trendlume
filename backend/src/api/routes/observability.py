"""Read-only, secret-free model and workflow execution logs."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.database import get_db
from src.core.security import redact_sensitive_text
from src.models.prompt_observation import PromptCallObservationModel
from src.models.task import TaskModel
from src.models.workflow import (
    WorkflowArtifactModel,
    WorkflowStepArtifactModel,
    WorkflowStepRunModel,
)
from src.schemas.common import APIResponse
from src.schemas.observability import (
    ModelCallLogResponse,
    PaginatedLogResponse,
    WorkflowStepLogResponse,
)

router = APIRouter(prefix="/observability", tags=["Observability"])


def _page(limit: int, offset: int) -> tuple[int, int]:
    return min(max(limit, 1), 100), max(offset, 0)


@router.get("/model-calls", response_model=APIResponse[PaginatedLogResponse])
async def list_model_calls(
    status: str | None = Query(None),
    provider: str | None = Query(None),
    task_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List persisted LLM invocation metadata; prompt and response bodies are never returned."""
    limit, offset = _page(limit, offset)
    query = select(PromptCallObservationModel)
    count_query = select(func.count()).select_from(PromptCallObservationModel)
    filters = []
    if status:
        filters.append(PromptCallObservationModel.status == status)
    if provider:
        filters.append(PromptCallObservationModel.provider == provider)
    if task_id:
        filters.append(PromptCallObservationModel.task_id == task_id)
    if filters:
        query = query.where(*filters)
        count_query = count_query.where(*filters)
    records = list((await db.scalars(
        query.order_by(PromptCallObservationModel.created_at.desc()).offset(offset).limit(limit)
    )).all())
    total = int((await db.scalar(count_query)) or 0)
    return APIResponse(data=PaginatedLogResponse(
        items=[ModelCallLogResponse.model_validate(item) for item in records],
        total=total,
        limit=limit,
        offset=offset,
    ))


@router.get("/workflow-steps", response_model=APIResponse[PaginatedLogResponse])
async def list_workflow_steps(
    status: str | None = Query(None),
    job_id: str | None = Query(None),
    task_id: str | None = Query(None),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    """List per-step execution outcomes without exposing persisted input/output payloads."""
    limit, offset = _page(limit, offset)
    query = select(WorkflowStepRunModel)
    count_query = select(func.count()).select_from(WorkflowStepRunModel)
    filters = []
    if status:
        filters.append(WorkflowStepRunModel.status == status)
    if job_id:
        filters.append(WorkflowStepRunModel.job_id == job_id)
    if task_id:
        filters.append(WorkflowStepRunModel.task_id == task_id)
    if filters:
        query = query.where(*filters)
        count_query = count_query.where(*filters)
    runs = list((await db.scalars(
        query.order_by(WorkflowStepRunModel.started_at.desc()).offset(offset).limit(limit)
    )).all())
    total = int((await db.scalar(count_query)) or 0)
    if not runs:
        return APIResponse(data=PaginatedLogResponse(items=[], total=total, limit=limit, offset=offset))
    task_rows = list((await db.scalars(
        select(TaskModel).where(TaskModel.id.in_({run.task_id for run in runs}))
    )).all())
    titles = {task.id: task.title for task in task_rows}
    artifact_counts = dict((await db.execute(
        select(WorkflowStepArtifactModel.step_run_id, func.count(WorkflowArtifactModel.id))
        .join(WorkflowArtifactModel, WorkflowArtifactModel.id == WorkflowStepArtifactModel.artifact_id)
        .where(WorkflowStepArtifactModel.step_run_id.in_({run.id for run in runs}))
        .group_by(WorkflowStepArtifactModel.step_run_id)
    )).all())
    items = [WorkflowStepLogResponse(
        id=run.id,
        task_id=run.task_id,
        job_id=run.job_id,
        task_title=titles.get(run.task_id),
        step_key=run.step_key,
        unit_key=run.unit_key,
        attempt=run.attempt,
        status=run.status,
        validity=run.validity,
        reused_from_id=run.reused_from_id,
        started_at=run.started_at,
        completed_at=run.completed_at,
        duration_ms=run.duration_ms,
        error_message=redact_sensitive_text(run.error_message or "", limit=500) or None,
        warning=redact_sensitive_text(run.warning or "", limit=500) or None,
        input_fingerprint=run.input_fingerprint,
        artifact_count=int(artifact_counts.get(run.id, 0)),
    ) for run in runs]
    return APIResponse(data=PaginatedLogResponse(items=items, total=total, limit=limit, offset=offset))
