from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DramaCharacterCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    appearance_rules: dict[str, Any] = Field(default_factory=dict)
    wardrobe_rules: dict[str, Any] = Field(default_factory=dict)
    voice_id: str | None = Field(default=None, max_length=120)


class DramaCharacterUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = None
    appearance_rules: dict[str, Any] | None = None
    wardrobe_rules: dict[str, Any] | None = None
    voice_id: str | None = Field(default=None, max_length=120)


class DramaCharacterResponse(DramaCharacterCreate):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    approval_status: str
    created_at: datetime
    updated_at: datetime


class DramaResourceDraftRequest(BaseModel):
    """Inputs for an editable AI continuity-library draft; never persists a resource."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["character", "location", "prop"]
    name: str = Field(min_length=1, max_length=160)
    existing_description: str = Field(default="", max_length=8_000)


class DramaResourceDraftResponse(BaseModel):
    description: str
    continuity_notes: str
    wardrobe_notes: str = ""
    voice_delivery: str = ""


class DramaResourceBulkApprovalResponse(BaseModel):
    """Result of approving all pending continuity resources in one project."""

    approved_count: int = Field(ge=0)
    resource_ids: list[str] = Field(default_factory=list)


class DramaReferenceImageGenerateRequest(BaseModel):
    """Generate editable reference images without approving the resources."""

    model_config = ConfigDict(extra="forbid")

    resource_ids: list[str] = Field(default_factory=list, max_length=100)
    overwrite: bool = False
    style_preset: str = Field(default="cinematic", max_length=80)
    provider: Literal["configured", "codex"] = "configured"


class DramaReferenceImageGenerateResult(BaseModel):
    resource_id: str
    kind: Literal["character", "location", "prop"]
    name: str
    status: Literal["generated", "skipped", "failed"]
    asset_id: str | None = None
    error: str | None = None


class DramaLocationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    visual_description: str = ""
    continuity_data: dict[str, Any] = Field(default_factory=dict)


class DramaLocationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    visual_description: str | None = None
    continuity_data: dict[str, Any] | None = None


class DramaLocationResponse(DramaLocationCreate):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    approval_status: str


class DramaPropCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    continuity_data: dict[str, Any] = Field(default_factory=dict)


class DramaPropUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=160)
    description: str | None = None
    continuity_data: dict[str, Any] | None = None


class DramaPropResponse(DramaPropCreate):
    model_config = ConfigDict(from_attributes=True)
    id: str
    project_id: str
    approval_status: str


class DramaTaskShotInput(BaseModel):
    """An editable shot belonging to a Drama scene."""

    model_config = ConfigDict(extra="forbid")

    action: str = ""
    character_ids: list[str] = Field(default_factory=list)
    location_id: str | None = None
    camera: str = ""
    framing: str = ""
    movement: str = ""
    duration_hint: float = Field(default=4.0, gt=0, le=600)
    visual_prompt: str = ""
    continuity_data: dict[str, Any] = Field(default_factory=dict)


class DramaTaskSceneInput(BaseModel):
    """An editable scene and its ordered shots for a Drama task."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=255)
    summary: str = ""
    location_id: str | None = None
    script_text: str = ""
    continuity_data: dict[str, Any] = Field(default_factory=dict)
    shots: list[DramaTaskShotInput] = Field(default_factory=list)


class DramaStoryboardUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenes: list[DramaTaskSceneInput] = Field(min_length=1)


SeasonPlanStatus = Literal["draft", "ready_for_script", "paused", "terminated"]
SeasonPlanAction = Literal["confirm_script", "pause", "resume", "terminate"]


class DramaSeasonPlanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    premise: str = Field(min_length=1, max_length=10_000)
    genre: str = Field(default="", max_length=120)
    episode_count: int = Field(ge=1, le=100)
    episode_duration_seconds: int = Field(default=90, ge=15, le=3_600)


class DramaPremiseDraftRequest(BaseModel):
    """Optional creative constraints for a non-persistent AI premise draft."""

    model_config = ConfigDict(extra="forbid")

    topic: str = Field(default="", max_length=2_000)
    genre: str = Field(default="", max_length=120)
    episode_count: int = Field(default=8, ge=1, le=100)
    episode_duration_seconds: int = Field(default=90, ge=15, le=3_600)


class DramaPremiseDraftResponse(BaseModel):
    premise: str = Field(min_length=1, max_length=10_000)


class DramaSeasonPlanActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: SeasonPlanAction
    expected_revision: int = Field(ge=1)
    reason: str = Field(default="", max_length=1_000)


class DramaSeasonEpisodeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    episode_number: int
    title: str
    synopsis: str
    core_conflict: str
    turning_point: str
    ending_hook: str
    opening_continuity: str
    scenes: list[dict[str, Any]]
    script_text: str
    status: str
    revision: int
    updated_at: datetime


class DramaSeasonPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    premise: str
    genre: str
    episode_count: int
    episode_duration_seconds: int
    aspect_ratio: str
    status: SeasonPlanStatus
    paused_from_status: str | None
    control_reason: str
    revision: int
    created_at: datetime
    updated_at: datetime
    episodes: list[DramaSeasonEpisodeResponse]


class DramaSeasonEpisodeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=255)
    synopsis: str | None = Field(default=None, min_length=1, max_length=10_000)
    core_conflict: str | None = Field(default=None, min_length=1, max_length=10_000)
    turning_point: str | None = Field(default=None, min_length=1, max_length=10_000)
    ending_hook: str | None = Field(default=None, min_length=1, max_length=10_000)
    opening_continuity: str | None = Field(default=None, min_length=1, max_length=10_000)
    scenes: list[dict[str, Any]] | None = None
    script_text: str | None = Field(default=None, min_length=1, max_length=50_000)
    expected_revision: int = Field(ge=1)


class DramaSeasonScriptRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    model_name: str
    prompt_version: str
    input_summary: str
    result_summary: str
    error_message: str
    created_at: datetime
    completed_at: datetime | None


class DramaAssetCandidateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    kind: str
    name: str
    description: str
    details: dict[str, Any]
    episode_numbers: list[int]
    evidence: list[str]
    status: str
    linked_resource_id: str | None


class DramaAssetCandidateSaveResponse(DramaAssetCandidateResponse):
    """A reviewed candidate after it has been saved as a pending resource."""


class DramaProductionReadinessResponse(BaseModel):
    ready: bool
    blocking_candidates: list[DramaAssetCandidateResponse]


class DramaEpisodeImpactResponse(BaseModel):
    episode_id: str
    revision: int
    affected_episode_numbers: list[int]
    affected_candidate_ids: list[str]
    affected_task_ids: list[str]
    requires_reapproval: bool


class DramaEpisodeRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    revision: int
    snapshot: dict[str, Any]
    created_at: datetime


class DramaEpisodeRegenerateRequest(BaseModel):
    scope: Literal["current", "affected"]
    expected_revision: int = Field(ge=1)


class DramaSeasonQualityReport(BaseModel):
    ready_for_delivery: bool
    issues: list[str]


class DramaContinuityExceptionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue_key: str = Field(pattern=r"^continuity:\d+$")
    reason: str = Field(min_length=1, max_length=1_000)
    episode_numbers: list[int] = Field(min_length=1, max_length=100)


class DramaContinuityExceptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    issue_key: str
    reason: str
    episode_numbers: list[int]
    created_at: datetime
