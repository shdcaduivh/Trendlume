"""Shared Task API projections used by all task-facing routes."""

from sqlalchemy import inspect

from src.schemas.scene import SceneResponse
from src.schemas.task import TaskDetailResponse, TaskResponse
from src.schemas.workflow import WorkflowJobResponse


def _apply_job(
    response: TaskResponse,
    task,
    job=None,
    *,
    scenes_count: int | None = None,
) -> TaskResponse:
    if scenes_count is not None:
        response.scenes_count = scenes_count
    if job:
        response.latest_job = WorkflowJobResponse.model_validate(job)
    return response


def task_response(task, job=None, *, scenes_count: int | None = None) -> TaskResponse:
    details = {
        "knowledge": task.knowledge_detail,
        "commerce": task.commerce_detail,
        "drama": task.drama_episode,
    }
    detail_type, detail = next(
        ((kind, value) for kind, value in details.items() if value is not None),
        (None, None),
    )
    if detail is None:
        raise ValueError(f"Task {task.id} is missing its mode-specific detail record.")
    task_data = {
        attribute.key: getattr(task, attribute.key)
        for attribute in inspect(task).mapper.column_attrs
    }
    detail_data = {
        attribute.key: getattr(detail, attribute.key)
        for attribute in inspect(detail).mapper.column_attrs
    }
    return _apply_job(
        TaskResponse.model_validate(
            {**task_data, "detail": {"type": detail_type, **detail_data}}
        ),
        task,
        job,
        scenes_count=scenes_count,
    )


def task_detail_response(task, job=None) -> TaskDetailResponse:
    base = task_response(task, job)
    return TaskDetailResponse(
        **base.model_dump(),
        scenes=[SceneResponse.model_validate(scene) for scene in task.scenes or []],
    )
