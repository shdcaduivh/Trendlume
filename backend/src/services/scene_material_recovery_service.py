from __future__ import annotations

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.asset import AssetModel
from src.models.project import ProjectAssetBindingModel
from src.models.scene import SceneModel
from src.models.task import TaskModel


class SceneMaterialRecoveryService:
    """Recover executable scenes from already-bound project scene clips.

    A failed or stale workflow must not claim that a task has no storyboard
    while its project still owns completed scene clips.  Recovery intentionally
    accepts only first-class ``scene_clip`` assets tagged for the same task;
    final videos and unrelated uploads are never promoted to a scene.
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    async def restore_if_missing(self, task: TaskModel) -> list[SceneModel]:
        existing = list(
            (await self.session.scalars(
                select(SceneModel)
                .where(SceneModel.task_id == task.id)
                .order_by(SceneModel.sequence_index)
            )).all()
        )
        if existing:
            return existing

        assets = list(
            (await self.session.scalars(
                select(AssetModel)
                .join(ProjectAssetBindingModel, ProjectAssetBindingModel.asset_id == AssetModel.id)
                .where(ProjectAssetBindingModel.project_id == task.project_id)
                .order_by(AssetModel.created_at)
            )).all()
        )
        clips = [
            asset
            for asset in assets
            if (asset.metadata_json or {}).get("type") == "scene_clip"
            and (asset.metadata_json or {}).get("task_id") == task.id
        ]
        restored: list[SceneModel] = []
        for index, asset in enumerate(clips):
            metadata = asset.metadata_json or {}
            source_scene_id = str(metadata.get("scene_id") or "")
            scene_id = source_scene_id or f"scene_{uuid4().hex[:12]}"
            collision = await self.session.get(SceneModel, scene_id)
            if collision is not None:
                scene_id = f"scene_{uuid4().hex[:12]}"
            scene = SceneModel(
                id=scene_id,
                task_id=task.id,
                sequence_index=index,
                narration_text="",
                visual_prompt="",
                duration_seconds=float(asset.duration_seconds or 4.0),
                layout_params={"input_source": "recovered_project_material"},
                visual_role="concept",
                claim_refs=[],
                source_refs=[],
                production_metadata={
                    "material_recovery": {
                        "source_asset_id": asset.id,
                        "source_scene_id": source_scene_id or None,
                        "reason": "task_had_no_scene_rows",
                    }
                },
                rendered_segment_asset_id=asset.id,
            )
            self.session.add(scene)
            restored.append(scene)
        if restored:
            await self.session.flush()
        return restored
