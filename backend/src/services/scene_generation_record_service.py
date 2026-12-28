from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.asset import AssetModel
from src.models.scene_generation import SceneGenerationRecordModel


class SceneGenerationRecordService:
    """Persist and recover scene outputs independently of workflow retries."""

    def __init__(self, session: AsyncSession, storage):
        self.session = session
        self.storage = storage

    async def reusable_asset_id(self, scene_id: str, stage: str) -> str | None:
        row = await self.session.scalar(
            select(SceneGenerationRecordModel).where(
                SceneGenerationRecordModel.scene_id == scene_id,
                SceneGenerationRecordModel.stage == stage,
                SceneGenerationRecordModel.status == "succeeded",
                SceneGenerationRecordModel.asset_id.is_not(None),
            )
        )
        return row.asset_id if row else None

    async def succeeded(self, *, task_id: str, scene_id: str, job_id: str | None, stage: str, asset: AssetModel, sha256: str | None, metadata: dict | None = None) -> None:
        row = await self._get_or_create(task_id, scene_id, stage)
        row.job_id = job_id
        row.status = "succeeded"
        row.asset_id = asset.id
        row.asset_url = self.storage.get_url(asset.file_path)
        row.file_path = asset.file_path
        row.sha256 = sha256
        row.metadata_json = dict(metadata or {})
        row.error_message = None

    async def failed(self, *, task_id: str, scene_id: str, job_id: str | None, stage: str, error_message: str) -> None:
        row = await self._get_or_create(task_id, scene_id, stage)
        # A provider failure must never overwrite a usable successful output.
        if row.status == "succeeded" and row.asset_id:
            return
        row.job_id = job_id
        row.status = "failed"
        row.error_message = error_message[:4000]

    async def _get_or_create(self, task_id: str, scene_id: str, stage: str) -> SceneGenerationRecordModel:
        row = await self.session.scalar(
            select(SceneGenerationRecordModel).where(
                SceneGenerationRecordModel.scene_id == scene_id,
                SceneGenerationRecordModel.stage == stage,
            )
        )
        if row is None:
            row = SceneGenerationRecordModel(
                id=f"scene_output_{uuid4().hex[:12]}", task_id=task_id, scene_id=scene_id, stage=stage
            )
            self.session.add(row)
            await self.session.flush()
        return row
