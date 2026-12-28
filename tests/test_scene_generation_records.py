import pytest
from sqlalchemy import select

from src.models.asset import AssetModel
from src.models.scene import SceneModel
from src.models.scene_generation import SceneGenerationRecordModel
from src.services.scene_generation_record_service import SceneGenerationRecordService


class _Storage:
    def get_url(self, file_path: str) -> str:
        return f"/api/v1/assets/files/{file_path}"


@pytest.mark.asyncio
async def test_successful_scene_output_is_reusable_and_not_overwritten_by_failure(test_session):
    scene = SceneModel(id="scene_record", task_id="task_record", sequence_index=0)
    asset = AssetModel(
        id="asset_record", asset_type="video", file_name="scene.mp4", file_path="generated/scene.mp4", mime_type="video/mp4"
    )
    test_session.add_all([scene, asset])
    await test_session.commit()
    service = SceneGenerationRecordService(test_session, _Storage())

    await service.succeeded(
        task_id=scene.task_id, scene_id=scene.id, job_id="job_record", stage="visual", asset=asset, sha256="a" * 64
    )
    await test_session.commit()
    assert await service.reusable_asset_id(scene.id, "visual") == asset.id

    await service.failed(
        task_id=scene.task_id, scene_id=scene.id, job_id="job_retry", stage="visual", error_message="provider timeout"
    )
    await test_session.commit()
    rows = list((await test_session.scalars(select(SceneGenerationRecordModel))).all())
    assert len(rows) == 1
    assert rows[0].status == "succeeded"
    assert rows[0].asset_url == "/api/v1/assets/files/generated/scene.mp4"
