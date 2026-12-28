import pytest

from src.models.asset import AssetModel
from src.models.project import ProjectAssetBindingModel, ProjectModel
from src.models.task import TaskModel
from src.services.scene_material_recovery_service import SceneMaterialRecoveryService


@pytest.mark.asyncio
async def test_recovers_only_task_tagged_scene_clips_when_scene_rows_are_missing(test_session):
    project = ProjectModel(id="project_recovery", name="Recovery", mode="knowledge")
    task = TaskModel(id="task_recovery", project_id=project.id, title="Recovery")
    clip = AssetModel(
        id="asset_scene_clip", asset_type="video", file_name="scene.mp4", file_path="clips/scene.mp4", mime_type="video/mp4",
        duration_seconds=7.5, metadata_json={"type": "scene_clip", "task_id": task.id, "scene_id": "original_scene"},
    )
    final_video = AssetModel(
        id="asset_final", asset_type="video", file_name="final.mp4", file_path="videos/final.mp4", mime_type="video/mp4",
        metadata_json={"type": "final_composition", "task_id": task.id},
    )
    test_session.add_all([
        project, task, clip, final_video,
        ProjectAssetBindingModel(id="binding_clip", project_id=project.id, asset_id=clip.id, purpose="workflow"),
        ProjectAssetBindingModel(id="binding_final", project_id=project.id, asset_id=final_video.id, purpose="workflow"),
    ])
    await test_session.commit()

    restored = await SceneMaterialRecoveryService(test_session).restore_if_missing(task)
    await test_session.commit()

    assert [(scene.id, scene.rendered_segment_asset_id, scene.duration_seconds) for scene in restored] == [
        ("original_scene", "asset_scene_clip", 7.5)
    ]
