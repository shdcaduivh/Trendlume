import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from tests.mocks import MockImageProvider

from src.api.app import create_app
from src.models.asset import AssetModel
from src.models.drama import DramaCharacterModel, DramaLocationModel, DramaPropModel
from src.models.production_context import ProductionContextSnapshotModel
from src.models.project import ProjectAssetBindingModel, ProjectModel
from src.models.publishing import SocialAccountModel
from src.models.task import TaskModel
from src.models.task_detail import DramaTaskDialogueLineModel
from src.models.template import ProjectTemplateModel
from src.models.workflow import WorkflowArtifactModel, WorkflowJobModel, WorkflowStepRunModel
from src.services.material_service import MaterialCandidateResponse, MaterialService
from src.services.production_context import ProductionContextCompiler
from src.services.production_job_service import ProductionJobService
from src.services.provider_manager import ProviderManager
from src.services.workflow_runtime import ArtifactSpec, WorkflowRuntime


def test_frontend_core_paths_are_registered_and_legacy_paths_are_absent():
    routes = set()
    for included in create_app().routes:
        router = getattr(included, "original_router", None)
        if router is None:
            continue
        prefix = included.include_context.prefix
        routes.update(
            (method, f"{prefix}{route.path}")
            for route in router.routes
            for method in getattr(route, "methods", set())
        )
    required = {
        ("GET", "/api/v1/tasks"),
        ("GET", "/api/v1/tasks/{task_id}"),
        ("PATCH", "/api/v1/tasks/{task_id}"),
        ("DELETE", "/api/v1/tasks/{task_id}"),
        ("POST", "/api/v1/tasks/{task_id}/approve"),
        ("GET", "/api/v1/tasks/{task_id}/readiness"),
        ("POST", "/api/v1/tasks/{task_id}/jobs"),
        ("GET", "/api/v1/tasks/{task_id}/jobs"),
        ("POST", "/api/v1/tasks/{task_id}/scenes/{scene_id}/skip"),
        ("GET", "/api/v1/tasks/{task_id}/scenes/{scene_id}/generation-records"),
        ("POST", "/api/v1/tasks/{task_id}/scenes/{scene_id}/restore-for-composition"),
        ("GET", "/api/v1/workflow-jobs/{job_id}"),
        ("POST", "/api/v1/workflow-jobs/{job_id}/retry"),
        ("POST", "/api/v1/workflow-jobs/{job_id}/cancel"),
        ("GET", "/api/v1/artifacts/{artifact_id}/download"),
        ("POST", "/api/v1/publishing/jobs"),
        ("GET", "/api/v1/projects/{project_id}/characters"),
        ("POST", "/api/v1/projects/{project_id}/characters"),
        ("PATCH", "/api/v1/projects/{project_id}/characters/{resource_id}"),
        ("POST", "/api/v1/projects/{project_id}/characters/{resource_id}/approve"),
        ("DELETE", "/api/v1/projects/{project_id}/characters/{resource_id}"),
        ("GET", "/api/v1/projects/{project_id}/locations"),
        ("POST", "/api/v1/projects/{project_id}/locations"),
        ("PATCH", "/api/v1/projects/{project_id}/locations/{resource_id}"),
        ("POST", "/api/v1/projects/{project_id}/locations/{resource_id}/approve"),
        ("DELETE", "/api/v1/projects/{project_id}/locations/{resource_id}"),
        ("GET", "/api/v1/projects/{project_id}/props"),
        ("POST", "/api/v1/projects/{project_id}/props"),
        ("PATCH", "/api/v1/projects/{project_id}/props/{resource_id}"),
        ("POST", "/api/v1/projects/{project_id}/props/{resource_id}/approve"),
        ("POST", "/api/v1/projects/{project_id}/product/generate-images"),
        ("POST", "/api/v1/assets/online-material/search"),
        ("GET", "/api/v1/assets/online-material/{candidate_id}/preview"),
        ("POST", "/api/v1/assets/online-material/import"),
        ("DELETE", "/api/v1/projects/{project_id}/props/{resource_id}"),
        ("GET", "/api/v1/projects/{project_id}/season-plans"),
        ("POST", "/api/v1/projects/{project_id}/season-plans"),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/actions",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/script-generations",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/automation-runs",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/script-runs",
        ),
        (
            "PATCH",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/revisions",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/restore/{revision_id}",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/regenerate",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/approve",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/approve-all",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/asset-extractions",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/asset-candidates",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/production-readiness",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/production-tasks",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/production-jobs",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/episodes/{episode_id}/production-job",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/quality-report",
        ),
        (
            "GET",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/continuity-exceptions",
        ),
        (
            "POST",
            "/api/v1/projects/{project_id}/season-plans/{season_plan_id}/continuity-exceptions",
        ),
    }
    assert required <= routes
    api_client = (Path(__file__).parents[1] / "frontend/src/lib/api-client.ts").read_text(
        encoding="utf-8"
    )
    forbidden = (
        "/tasks/${taskId}/generate",
        "/tasks/${taskId}/retry",
        "/tasks/${taskId}/resume",
        "/tasks/${taskId}/workflow",
        "/tasks/${taskId}/compose",
        "/tasks/${taskId}/publish",
        "/tasks/${taskId}/schedule",
        "/commerce-preflight",
    )
    assert not any(path in api_client for path in forbidden)
    registered_paths = {path for _, path in routes}
    static_client_paths = {
        "/api/v1" + value.split("?", 1)[0]
        for value in re.findall(r'["`](/[^"`$]*)["`]', api_client)
        if value != "/api/v1"
    }
    assert static_client_paths <= registered_paths
    task_dialog = (
        Path(__file__).parents[1]
        / "frontend/src/components/projects/production-task-dialog.tsx"
    ).read_text(encoding="utf-8")
    publishing_service = (
        Path(__file__).parents[1] / "backend/src/services/publishing_service.py"
    ).read_text(encoding="utf-8")
    assert "scheduled_publish" not in task_dialog
    assert "prepare_task_publishing" not in publishing_service


@pytest.mark.asyncio
async def test_commerce_product_image_generation_binds_auditable_assets(
    client, monkeypatch
):
    project = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Commerce", "mode": "commerce", "commerce_profile": {}},
        )
    ).json()["data"]
    await client.put(
        f"/api/v1/projects/{project['id']}/product",
        json={"title": "旅行保温杯", "brand": "Trendlume", "description": "不锈钢保温杯"},
    )

    async def mock_get_image(_self):
        return MockImageProvider()

    monkeypatch.setattr(ProviderManager, "get_image", mock_get_image)
    response = await client.post(
        f"/api/v1/projects/{project['id']}/product/generate-images",
        json={"kind": "detail", "count": 2},
    )
    assert response.status_code == 200
    results = response.json()["data"]
    assert [item["status"] for item in results] == ["generated", "generated"], results
    assert all(item["role"] == "detail_image" and item["asset"] for item in results)

    product = (await client.get(f"/api/v1/projects/{project['id']}/product")).json()["data"]
    generated_assets = [item for item in product["assets"] if item["role"] == "detail_image"]
    assert len(generated_assets) == 2


@pytest.mark.asyncio
async def test_online_material_preview_searches_without_importing_or_downloading(
    client, monkeypatch
):
    project = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Preview", "mode": "knowledge", "knowledge_profile": {}},
        )
    ).json()["data"]

    async def mock_search(_self, _project_id, _request):
        return "cache", False, [
            MaterialCandidateResponse(
                candidate_id="mat_preview",
                provider="pixabay",
                external_id="123",
                title="City night",
                duration_seconds=8,
                width=1080,
                height=1920,
            )
        ]

    async def mock_preview(_self, _project_id, candidate_id, **_kwargs):
        assert candidate_id == "mat_preview"
        return "https://cdn.pixabay.com/video/preview.mp4"

    monkeypatch.setattr(MaterialService, "search", mock_search)
    monkeypatch.setattr(MaterialService, "preview_url", mock_preview)
    search = await client.post(
        "/api/v1/assets/online-material/search",
        json={"project_id": project["id"], "keyword": "city night"},
    )
    assert search.status_code == 200
    assert search.json()["data"]["candidates"][0]["candidate_id"] == "mat_preview"

    preview = await client.get(
        "/api/v1/assets/online-material/mat_preview/preview",
        params={"project_id": project["id"]},
        follow_redirects=False,
    )
    assert preview.status_code == 307
    assert preview.headers["location"] == "https://cdn.pixabay.com/video/preview.mp4"


def test_production_snapshot_inherits_project_template_unless_task_overrides_it():
    project = ProjectModel(id="project-template", name="Drama", mode="drama")
    project.template = ProjectTemplateModel(
        id="template-static",
        project_id=project.id,
        template_id="static_bulletin_flash",
        template_version="1",
        style_preset="dramatic",
        custom_css=".title { color: white; }",
        params={"headline": "唐僧取经"},
    )
    task = TaskModel(
        id="task-template",
        project_id=project.id,
        title="第一集",
        generation_settings={},
    )

    inherited = ProductionContextCompiler.effective_generation_settings(project, task)

    assert inherited["template_id"] == "static_bulletin_flash"
    assert inherited["template_params"] == {"headline": "唐僧取经"}
    assert inherited["style_preset"] == "dramatic"

    task.generation_settings = {"template_id": "image_editorial_warm"}
    overridden = ProductionContextCompiler.effective_generation_settings(project, task)
    assert overridden["template_id"] == "image_editorial_warm"


def test_legacy_retry_detects_when_a_project_template_changed():
    project = ProjectModel(id="project-retry", name="Drama", mode="drama")
    project.template = ProjectTemplateModel(
        id="template-static",
        project_id=project.id,
        template_id="static_bulletin_flash",
        template_version="1",
    )
    task = TaskModel(id="task-retry", project_id=project.id, title="第一集")
    task.project = project
    snapshot = ProductionContextSnapshotModel(
        id="snapshot-old-template",
        task_id=task.id,
        project_id=project.id,
        mode="drama",
        context_hash="0" * 64,
        context_payload={
            "task": {"generation_settings": {"template_id": "image_gallery_matted", "template_version": "1"}}
        },
    )

    assert ProductionJobService._template_changed(task, snapshot)


@pytest.mark.asyncio
async def test_job_history_and_detail_include_stages_and_artifacts(
    client, test_session, monkeypatch
):
    project = (await client.post("/api/v1/projects", json={
        "name": "Knowledge", "mode": "knowledge", "knowledge_profile": {"domain": "science"},
    })).json()["data"]
    task = (await client.post(f"/api/v1/projects/{project['id']}/tasks", json={
        "title": "Task", "detail": {"type": "knowledge", "topic": "Topic"},
    })).json()["data"]
    await client.post(f"/api/v1/tasks/{task['id']}/approve")

    async def providers(self, **kwargs):
        return {"llm": {"provider_id": "test"}}

    monkeypatch.setattr(
        "src.services.provider_manager.ProviderManager.capture_snapshot", providers
    )
    job = (await client.post(f"/api/v1/tasks/{task['id']}/jobs")).json()["data"]
    run = WorkflowStepRunModel(
        id="run_contract",
        task_id=task["id"],
        job_id=job["id"],
        step_key="composition",
        unit_key="",
        attempt=1,
        input_fingerprint="0" * 64,
        input_payload={},
        status="completed",
        validity="valid",
        started_at=datetime.now(UTC),
    )
    artifact = WorkflowArtifactModel(
        id="artifact_contract",
        job_id=job["id"],
        task_id=task["id"],
        step_run_id=run.id,
        kind="final_video",
        relative_path="workflow/test/final.mp4",
        size_bytes=10,
        sha256="1" * 64,
        source="generated",
    )
    test_session.add_all([run, artifact])
    await test_session.commit()

    history = (await client.get(f"/api/v1/tasks/{task['id']}/jobs")).json()["data"]
    assert [item["id"] for item in history] == [job["id"]]
    global_tasks = (await client.get("/api/v1/tasks")).json()["data"]
    assert global_tasks[0]["latest_job"]["id"] == job["id"]
    project_tasks = (
        await client.get(f"/api/v1/projects/{project['id']}/tasks")
    ).json()["data"]
    assert project_tasks[0]["latest_job"]["id"] == job["id"]
    detail = (await client.get(f"/api/v1/workflow-jobs/{job['id']}")).json()["data"]
    assert detail["stages"][0]["step_key"] == "composition"
    assert detail["artifacts"][0]["kind"] == "final_video"
    assert detail["stages"][0]["artifacts"][0]["id"] == artifact.id


@pytest.mark.asyncio
async def test_replace_task_scenes_api_returns_replacement_scenes(client):
    project = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Storyboard", "mode": "knowledge", "knowledge_profile": {}},
        )
    ).json()["data"]
    task = (
        await client.post(
            f"/api/v1/projects/{project['id']}/tasks",
            json={"title": "Storyboard task", "detail": {"type": "knowledge", "topic": "Topic"}},
        )
    ).json()["data"]

    response = await client.put(
        f"/api/v1/tasks/{task['id']}/scenes",
        json={
            "scenes": [
                {
                    "sequence_index": 0,
                    "narration_text": "第一镜",
                    "visual_prompt": "A bright studio scene",
                }
            ]
        },
    )

    assert response.status_code == 200
    scenes = response.json()["data"]
    assert len(scenes) == 1
    assert scenes[0]["task_id"] == task["id"]
    assert scenes[0]["narration_text"] == "第一镜"


@pytest.mark.asyncio
async def test_artifact_download_rejects_wrong_job(client, test_session):
    artifact = await test_session.get(WorkflowArtifactModel, "missing")
    assert artifact is None
    response = await client.get(
        "/api/v1/artifacts/missing/download", params={"job_id": "wrong"}
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_project_assets_cannot_cross_project_boundary(client, test_session):
    project_a = (await client.post("/api/v1/projects", json={
        "name": "A", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    project_b = (await client.post("/api/v1/projects", json={
        "name": "B", "mode": "commerce", "commerce_profile": {},
    })).json()["data"]
    asset = AssetModel(id="asset_a", asset_type="image", file_name="a.png", file_path="assets/a.png", mime_type="image/png")
    test_session.add_all([asset, ProjectAssetBindingModel(
        id="binding_a", project_id=project_a["id"], asset_id=asset.id, purpose="upload", metadata_json={},
    )])
    await test_session.commit()
    bind = await client.post(f"/api/v1/projects/{project_b['id']}/assets", json={"asset_id": asset.id, "purpose": "reference"})
    assert bind.status_code == 422
    await client.put(f"/api/v1/projects/{project_b['id']}/product", json={"title": "Product"})
    product_asset = await client.post(f"/api/v1/projects/{project_b['id']}/product/assets", json={"asset_id": asset.id})
    assert product_asset.status_code == 422


@pytest.mark.asyncio
async def test_unified_readiness_blocks_incomplete_modes(client):
    knowledge = (await client.post("/api/v1/projects", json={
        "name": "K", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    knowledge_task = (await client.post(f"/api/v1/projects/{knowledge['id']}/tasks", json={
        "title": "K", "detail": {"type": "knowledge", "topic": "Topic"},
    })).json()["data"]
    pending = (await client.get(f"/api/v1/tasks/{knowledge_task['id']}/readiness")).json()["data"]
    assert pending["ready"] is False
    await client.post(f"/api/v1/tasks/{knowledge_task['id']}/approve")
    ready = (await client.get(f"/api/v1/tasks/{knowledge_task['id']}/readiness")).json()["data"]
    assert ready["ready"] is True

    commerce = (await client.post("/api/v1/projects", json={
        "name": "C", "mode": "commerce", "commerce_profile": {},
    })).json()["data"]
    commerce_task = (await client.post(f"/api/v1/projects/{commerce['id']}/tasks", json={
        "title": "C", "detail": {"type": "commerce", "creative_angle": "demo"},
    })).json()["data"]
    await client.post(f"/api/v1/tasks/{commerce_task['id']}/approve")
    commerce_ready = (await client.get(f"/api/v1/tasks/{commerce_task['id']}/readiness")).json()["data"]
    assert commerce_ready["ready"] is False
    assert {item["key"] for item in commerce_ready["checks"] if item["status"] == "error"} == {"commerce_product", "commerce_assets"}

    drama = (await client.post("/api/v1/projects", json={
        "name": "D", "mode": "drama",
        "drama_profile": {"series_title": "Series"}, "drama_style_guide": {},
    })).json()["data"]
    drama_task = (await client.post(f"/api/v1/projects/{drama['id']}/tasks", json={
        "title": "D", "detail": {"type": "drama", "episode_number": 1},
    })).json()["data"]
    await client.post(f"/api/v1/tasks/{drama_task['id']}/approve")
    drama_ready = (await client.get(f"/api/v1/tasks/{drama_task['id']}/readiness")).json()["data"]
    assert drama_ready["ready"] is False
    assert {"drama_characters", "drama_locations", "drama_props"} <= {item["key"] for item in drama_ready["checks"] if item["status"] == "error"}


@pytest.mark.asyncio
async def test_publishing_requires_successful_job_final_video_and_schedules_it(
    client, test_session, monkeypatch
):
    project = (await client.post("/api/v1/projects", json={
        "name": "Publish", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    other_project = (await client.post("/api/v1/projects", json={
        "name": "Other", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    task = (await client.post(f"/api/v1/projects/{project['id']}/tasks", json={
        "title": "Ready", "detail": {"type": "knowledge", "topic": "Ready"},
    })).json()["data"]
    await client.post(f"/api/v1/tasks/{task['id']}/approve")

    async def providers(self, **kwargs):
        return {"llm": {"provider_id": "test"}}

    monkeypatch.setattr(
        "src.services.provider_manager.ProviderManager.capture_snapshot", providers
    )
    workflow = (await client.post(f"/api/v1/tasks/{task['id']}/jobs")).json()["data"]
    workflow_model = await test_session.get(WorkflowJobModel, workflow["id"])
    workflow_model.status = "completed"
    asset = AssetModel(
        id="publish_video",
        asset_type="video",
        file_name="final.mp4",
        file_path="tests/final.mp4",
        mime_type="video/mp4",
    )
    run = WorkflowStepRunModel(
        id="run_publish",
        task_id=task["id"],
        job_id=workflow["id"],
        step_key="composition",
        unit_key="",
        attempt=1,
        input_fingerprint="2" * 64,
        input_payload={},
        status="completed",
        validity="valid",
    )
    artifact = WorkflowArtifactModel(
        id="artifact_publish",
        job_id=workflow["id"],
        task_id=task["id"],
        step_run_id=run.id,
        asset_id=asset.id,
        kind="final_video",
        relative_path=asset.file_path,
        size_bytes=10,
        sha256="3" * 64,
        source="generated",
    )
    account = SocialAccountModel(
        id="account_publish",
        platform="douyin",
        account_name="Publisher",
        status="active",
    )
    test_session.add_all([asset, run, artifact, account])
    await test_session.commit()

    async def validated_asset(self, asset_id, *args, **kwargs):
        return await test_session.get(AssetModel, asset_id)

    monkeypatch.setattr(
        "src.services.publishing_service.PublishingService._validate_publish_asset",
        validated_asset,
    )
    payload = {
        "project_id": other_project["id"],
        "workflow_job_id": workflow["id"],
        "artifact_id": artifact.id,
        "account_id": account.id,
        "platform": "douyin",
        "title": "Publish",
    }
    assert (await client.post("/api/v1/publishing/jobs", json=payload)).status_code == 422

    submit = AsyncMock()
    monkeypatch.setattr("src.api.routes.publishing.task_manager.submit_task", submit)
    payload["project_id"] = project["id"]
    payload["scheduled_at"] = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    response = await client.post("/api/v1/publishing/jobs", json=payload)
    assert response.status_code == 201, response.text
    assert response.json()["data"]["status"] == "scheduled"
    submit.assert_awaited_once()


@pytest.mark.asyncio
async def test_workflow_artifacts_enforce_project_asset_ownership(
    client, test_session, monkeypatch, tmp_path
):
    project = (await client.post("/api/v1/projects", json={
        "name": "Owner", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    other = (await client.post("/api/v1/projects", json={
        "name": "Other", "mode": "knowledge", "knowledge_profile": {},
    })).json()["data"]
    task = (await client.post(f"/api/v1/projects/{project['id']}/tasks", json={
        "title": "Owner task", "detail": {"type": "knowledge", "topic": "Owner"},
    })).json()["data"]
    await client.post(f"/api/v1/tasks/{task['id']}/approve")

    async def providers(self, **kwargs):
        return {"llm": {"provider_id": "test"}}

    monkeypatch.setattr(
        "src.services.provider_manager.ProviderManager.capture_snapshot", providers
    )
    job_data = (await client.post(f"/api/v1/tasks/{task['id']}/jobs")).json()["data"]
    job = await test_session.get(WorkflowJobModel, job_data["id"])
    job.status = "running"
    job.lease_token = "lease_contract"

    foreign_asset = AssetModel(
        id="foreign_runtime_asset",
        asset_type="image",
        file_name="foreign.json",
        file_path="foreign.json",
        mime_type="application/json",
    )
    foreign_binding = ProjectAssetBindingModel(
        id="foreign_runtime_binding",
        project_id=other["id"],
        asset_id=foreign_asset.id,
        purpose="reference",
        metadata_json={},
    )
    run = WorkflowStepRunModel(
        id="foreign_runtime_run",
        task_id=task["id"],
        job_id=job.id,
        step_key="script",
        unit_key="",
        attempt=1,
        input_fingerprint="4" * 64,
        input_payload={},
        status="running",
        validity="valid",
    )
    test_session.add_all([foreign_asset, foreign_binding, run])
    await test_session.commit()
    output = tmp_path / "foreign.json"
    output.write_text("{}", encoding="utf-8")
    runtime = WorkflowRuntime(test_session, tmp_path, job.id, "lease_contract")
    with pytest.raises(ValueError, match="does not belong"):
        await runtime.complete(
            run,
            [ArtifactSpec(path=output, kind="script", asset_id=foreign_asset.id)],
        )


@pytest.mark.asyncio
async def test_all_modes_reach_approved_job_and_artifact(
    client, test_session, monkeypatch
):
    async def providers(self, **kwargs):
        return {"llm": {"provider_id": "test"}}

    monkeypatch.setattr(
        "src.services.provider_manager.ProviderManager.capture_snapshot", providers
    )
    cases = (
        (
            "knowledge",
            {"name": "Knowledge", "mode": "knowledge", "knowledge_profile": {}},
            {"type": "knowledge", "topic": "Topic"},
        ),
        (
            "commerce",
            {"name": "Commerce", "mode": "commerce", "commerce_profile": {}},
            {"type": "commerce", "creative_angle": "direct"},
        ),
        (
            "drama",
            {
                "name": "Drama",
                "mode": "drama",
                "drama_profile": {"series_title": "Series"},
                "drama_style_guide": {},
            },
            {"type": "drama", "episode_number": 1},
        ),
    )
    for index, (mode, project_payload, detail) in enumerate(cases):
        project = (await client.post("/api/v1/projects", json=project_payload)).json()["data"]
        if mode == "commerce":
            asset = AssetModel(
                id="commerce_closure_asset",
                asset_type="image",
                file_name="product.png",
                file_path="product.png",
                mime_type="image/png",
            )
            binding = ProjectAssetBindingModel(
                id="commerce_closure_binding",
                project_id=project["id"],
                asset_id=asset.id,
                purpose="product",
                metadata_json={},
            )
            test_session.add_all([asset, binding])
            await test_session.commit()
            await client.put(
                f"/api/v1/projects/{project['id']}/product",
                json={"title": "Product"},
            )
            await client.post(
                f"/api/v1/projects/{project['id']}/product/assets",
                json={"asset_id": asset.id},
            )
        elif mode == "drama":
            test_session.add_all(
                [
                    DramaCharacterModel(
                        id="closure_character",
                        project_id=project["id"],
                        name="Character",
                        voice_id="zh-CN-XiaoxiaoNeural",
                        approval_status="approved",
                    ),
                    DramaLocationModel(
                        id="closure_location",
                        project_id=project["id"],
                        name="Location",
                        approval_status="approved",
                    ),
                    DramaPropModel(
                        id="closure_prop",
                        project_id=project["id"],
                        name="Prop",
                        approval_status="approved",
                    ),
                ]
            )
            await test_session.commit()

        task = (await client.post(f"/api/v1/projects/{project['id']}/tasks", json={
            "title": f"{mode} task", "detail": detail,
        })).json()["data"]
        if mode == "drama":
            storyboard = await client.put(
                f"/api/v1/tasks/{task['id']}/drama-storyboard",
                json={
                    "scenes": [
                        {
                            "title": "Opening",
                            "location_id": "closure_location",
                            "shots": [
                                {
                                    "action": "Character enters the location.",
                                    "character_ids": ["closure_character"],
                                    "location_id": "closure_location",
                                    "visual_prompt": "Character in location",
                                }
                            ],
                        }
                    ]
                },
            )
            assert storyboard.status_code == 200
            approved_storyboard = await client.post(
                f"/api/v1/tasks/{task['id']}/drama-storyboard/approve"
            )
            assert approved_storyboard.status_code == 200
            shot_id = storyboard.json()["data"][0]["shots"][0]["id"]
            test_session.add(
                DramaTaskDialogueLineModel(
                    id="closure_dialogue",
                    shot_id=shot_id,
                    sequence_index=0,
                    character_id="closure_character",
                    speaker_name="Character",
                    text="I am here.",
                    delivery="calm",
                    timing_hint="opening",
                )
            )
            await test_session.commit()
        await client.post(f"/api/v1/tasks/{task['id']}/approve")
        job_response = await client.post(f"/api/v1/tasks/{task['id']}/jobs")
        assert job_response.status_code == 201, job_response.text
        job = job_response.json()["data"]
        run = WorkflowStepRunModel(
            id=f"closure_run_{mode}",
            task_id=task["id"],
            job_id=job["id"],
            step_key="composition",
            unit_key="",
            attempt=1,
            input_fingerprint=str(index + 5) * 64,
            input_payload={},
            status="completed",
            validity="valid",
        )
        artifact = WorkflowArtifactModel(
            id=f"closure_artifact_{mode}",
            job_id=job["id"],
            task_id=task["id"],
            step_run_id=run.id,
            kind="final_video",
            relative_path=f"workflow/{mode}/final.mp4",
            size_bytes=10,
            sha256=str(index + 5) * 64,
            source="generated",
        )
        test_session.add_all([run, artifact])
        await test_session.commit()
        detail_response = (
            await client.get(f"/api/v1/workflow-jobs/{job['id']}")
        ).json()["data"]
        assert detail_response["artifacts"][0]["kind"] == "final_video"
