import pytest
from httpx import AsyncClient


async def _project(client: AsyncClient, mode: str = "drama") -> dict:
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "Season planning",
            "description": "test project",
            "mode": mode,
            "aspect_ratio": "9:16",
            "drama_profile": {"series_title": "测试短剧"} if mode == "drama" else None,
            "knowledge_profile": {} if mode == "knowledge" else None,
        },
    )
    assert response.status_code == 201
    return response.json()["data"]


@pytest.mark.asyncio
async def test_create_drama_season_plan_and_control_lifecycle(client: AsyncClient):
    project = await _project(client)
    created = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans",
        json={
            "premise": "失忆律师在旧城区追查一封匿名信的来源。",
            "genre": "都市悬疑",
            "episode_count": 3,
            "episode_duration_seconds": 90,
        },
    )
    assert created.status_code == 201
    plan = created.json()["data"]
    assert plan["status"] == "draft"
    assert [episode["episode_number"] for episode in plan["episodes"]] == [1, 2, 3]
    assert {episode["status"] for episode in plan["episodes"]} == {"pending"}

    confirmed = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "confirm_script", "expected_revision": plan["revision"]},
    )
    assert confirmed.status_code == 200
    ready = confirmed.json()["data"]
    assert ready["status"] == "ready_for_script"

    paused = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "pause", "expected_revision": ready["revision"], "reason": "人工检查"},
    )
    assert paused.status_code == 200
    paused_plan = paused.json()["data"]
    assert paused_plan["status"] == "paused"
    assert paused_plan["paused_from_status"] == "ready_for_script"

    resumed = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "resume", "expected_revision": paused_plan["revision"]},
    )
    assert resumed.status_code == 200
    assert resumed.json()["data"]["status"] == "ready_for_script"


@pytest.mark.asyncio
async def test_season_plan_requires_drama_project_and_rejects_stale_updates(client: AsyncClient):
    project = await _project(client, mode="knowledge")
    response = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans",
        json={"premise": "不能创建", "episode_count": 2},
    )
    assert response.status_code == 422

    drama_project = await _project(client)
    created = await client.post(
        f"/api/v1/projects/{drama_project['id']}/season-plans",
        json={"premise": "可恢复的计划", "episode_count": 2},
    )
    plan = created.json()["data"]
    stale = await client.post(
        f"/api/v1/projects/{drama_project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "pause", "expected_revision": plan["revision"] + 1},
    )
    assert stale.status_code == 409

    terminated = await client.post(
        f"/api/v1/projects/{drama_project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "terminate", "expected_revision": plan["revision"]},
    )
    assert terminated.status_code == 200
    listed = await client.get(f"/api/v1/projects/{drama_project['id']}/season-plans")
    assert listed.status_code == 200
    assert listed.json()["data"]["status"] == "terminated"
