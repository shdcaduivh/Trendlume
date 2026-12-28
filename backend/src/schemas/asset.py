from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from src.domain.enums import AssetType


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str | None = None
    asset_type: AssetType
    file_name: str
    file_path: str
    mime_type: str
    file_size_bytes: int
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AssetBatchRequest(BaseModel):
    asset_ids: list[str] = Field(min_length=1, max_length=100)


class OnlineMaterialSearchRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    keyword: str = Field(min_length=1, max_length=300)
    provider_id: str | None = Field(default=None, max_length=64)
    aspect_ratio: str = Field(default="9:16", pattern=r"^(9:16|16:9|1:1)$")
    min_duration_seconds: float = Field(default=0, ge=0, le=3600)
    limit: int = Field(default=12, ge=1, le=40)


class OnlineMaterialCandidate(BaseModel):
    candidate_id: str
    provider: str
    external_id: str
    title: str
    source_page_url: str | None = None
    author: str | None = None
    author_url: str | None = None
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None


class OnlineMaterialSearchResponse(BaseModel):
    cached: bool
    candidates: list[OnlineMaterialCandidate]


class OnlineMaterialImportRequest(BaseModel):
    project_id: str = Field(min_length=1, max_length=64)
    candidate_id: str = Field(min_length=1, max_length=80)
    provider_id: str | None = Field(default=None, max_length=64)
    aspect_ratio: str = Field(default="9:16", pattern=r"^(9:16|16:9|1:1)$")


class OnlineMaterialImportResponse(BaseModel):
    asset_id: str
    reused: bool


class AssetBatchTagsRequest(AssetBatchRequest):
    tags: list[str] = Field(min_length=1, max_length=20)


class AssetBatchSkippedItem(BaseModel):
    id: str
    reason: str


class AssetBatchResult(BaseModel):
    deleted_ids: list[str] = Field(default_factory=list)
    updated_ids: list[str] = Field(default_factory=list)
    skipped: list[AssetBatchSkippedItem] = Field(default_factory=list)
