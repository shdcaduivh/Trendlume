from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ModelCallLogResponse(BaseModel):
    """Secret-free model invocation record suitable for the operations UI."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str | None = None
    job_id: str | None = None
    step_run_id: str | None = None
    prompt_id: str
    prompt_version: str
    provider: str
    model: str | None = None
    started_at: datetime
    completed_at: datetime
    latency_ms: int
    status: str
    failure_category: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    mode: str
    native_json_schema: bool
    repair_count: int
    fallback_count: int
    input_sha256: str
    input_chars: int
    output_sha256: str | None = None
    output_chars: int | None = None
    token_usage: dict[str, int | float] | None = None
    error_summary: str | None = None
    created_at: datetime

    @field_validator("started_at", "completed_at", "created_at", mode="before")
    @classmethod
    def normalize_utc(cls, value: datetime | str) -> datetime | str:
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class WorkflowStepLogResponse(BaseModel):
    """Concise per-step execution log; raw inputs and outputs remain artifacts."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    task_id: str
    job_id: str
    task_title: str | None = None
    step_key: str
    unit_key: str
    attempt: int
    status: str
    validity: str
    reused_from_id: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error_message: str | None = None
    warning: str | None = None
    input_fingerprint: str
    artifact_count: int = 0

    @field_validator("started_at", "completed_at", mode="before")
    @classmethod
    def normalize_utc(cls, value: datetime | str | None) -> datetime | str | None:
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class PaginatedLogResponse(BaseModel):
    items: list[Any] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
