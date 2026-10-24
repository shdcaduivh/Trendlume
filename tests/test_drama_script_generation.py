import re

import pytest
from pydantic import BaseModel
from sqlalchemy import select
from tests.test_drama_season_plans import _project

from src.models.drama_season import DramaSeasonEpisodeModel
from src.models.task_detail import (
    DramaTaskDialogueLineModel,
    DramaTaskSceneModel,
    DramaTaskShotModel,
)
from src.services.drama_script_service import DramaScriptService


class ScriptLLM:
    name = "test-drama-llm"

    async def generate_structured(self, prompt, schema_class: type[BaseModel], **kwargs):
        assert "恰好 2 集" in prompt
        return schema_class.model_validate(
            {
                "episodes": [
                    {
                        "episode_number": 1,
                        "title": "第一集",
                        "synopsis": "开端",
                        "core_conflict": "身份危机",
                        "turning_point": "发现线索",
                        "ending_hook": "门外来客",
                        "scenes": [{"location": "街头", "dialogue_lines": [{"speaker_name": "林夏", "text": "我不能再等了。", "delivery": "急切"}]}],
                        "script_text": "第一集剧本",
                    },
                    {
                        "episode_number": 2,
                        "title": "第二集",
                        "synopsis": "升级",
                        "core_conflict": "真相对决",
                        "turning_point": "证据反转",
                        "ending_hook": "未完待续",
                        "scenes": [{"location": "办公室", "dialogue_lines": [{"speaker_name": "林夏", "text": "门外是谁？", "delivery": "警惕"}]}],
                        "script_text": "第二集剧本",
                    },
                ]
            }
        )


class AssetLLM:
    name = "test-asset-llm"

    async def generate_structured(self, _prompt, schema_class: type[BaseModel], **_kwargs):
        return schema_class.model_validate({"assets": [{"kind": "character", "name": "林夏", "description": "短发律师", "episode_numbers": [1], "evidence": ["林夏进入办公室"]}]})


class AutomationLLM:
    name = "test-automation-llm"

    async def generate_structured(self, prompt, schema_class: type[BaseModel], **_kwargs):
        if schema_class.__name__ == "GeneratedDramaSeason":
            return await ScriptLLM().generate_structured(prompt, schema_class)
        return await AssetLLM().generate_structured(prompt, schema_class)


class PremiseLLM:
    name = "test-premise-llm"

    async def generate_structured(self, prompt, schema_class: type[BaseModel], **_kwargs):
        assert "历史悬疑" in prompt
        assert "8 集" in prompt
        return schema_class.model_validate(
            {"premise": "冷宫史官为替失踪的姐姐洗冤，循着一枚裂纹玉佩查到皇城密道。每次接近真相，都有人以更高代价逼她改写史书；她必须在守住亲情、揭穿皇权与保全无辜者之间做出选择，并在每一集的反转中找到失踪案的新证据。"}
        )


class LegacyScriptLLM:
    name = "test-legacy-script-llm"

    async def generate_structured(self, _prompt, schema_class: type[BaseModel], **_kwargs):
        return schema_class.model_validate(
            {
                "episodes": [
                    {
                        "episode_number": 1,
                        "title": "旧剧本",
                        "synopsis": "林夏发现线索",
                        "core_conflict": "线索即将丢失",
                        "turning_point": "门锁被撬开",
                        "ending_hook": "黑影现身",
                        "scenes": [{"title": "办公室", "summary": "林夏在办公室翻找线索"}],
                        "script_text": "林夏在办公室寻找线索，黑影突然靠近。",
                    }
                ]
            }
        )


class DialogueFallbackLLM:
    name = "test-dialogue-fallback-llm"

    async def generate_structured(self, _prompt, schema_class: type[BaseModel], **_kwargs):
        return schema_class.model_validate(
            {
                "scenes": [
                    {
                        "scene_index": 0,
                        "dialogue_lines": [
                            {"speaker_name": "林夏", "text": "这枚钥匙就在这里。", "delivery": "压低声音"}
                        ],
                    }
                ]
            }
        )


def test_scene_dialogue_supports_legacy_character_and_line_fields():
    dialogue = DramaScriptService._dialogue_from_scene(
        {
            "dialogue": [
                {"character": "小美", "line": "我会一直等你。", "delivery": "哽咽"},
                {"character": "小朋友们", "line": "不应进入角色配音。"},
            ]
        },
        "小美：不应回退到整集剧本。",
        {"小美": object()},
    )

    assert dialogue == [
        {
            "speaker_name": "小美",
            "text": "我会一直等你。",
            "delivery": "哽咽",
            "timing_hint": "",
        },
    ]


@pytest.mark.asyncio
async def test_bulk_approve_drama_continuity_resources(client):
    project = await _project(client)
    created = []
    for path, payload in (
        ("characters", {"name": "林夏", "description": "律师"}),
        ("locations", {"name": "办公室", "visual_description": "深夜办公室"}),
        ("props", {"name": "钥匙", "description": "铜钥匙"}),
    ):
        response = await client.post(f"/api/v1/projects/{project['id']}/{path}", json=payload)
        assert response.status_code == 201
        created.append(response.json()["data"]["id"])

    approved = await client.post(f"/api/v1/projects/{project['id']}/resources/approve-all")
    assert approved.status_code == 200
    assert approved.json()["data"] == {
        "approved_count": 3,
        "resource_ids": created,
    }
    for path in ("characters", "locations", "props"):
        listed = await client.get(f"/api/v1/projects/{project['id']}/{path}")
        assert listed.status_code == 200
        assert listed.json()["data"][0]["approval_status"] == "approved"

    repeated = await client.post(f"/api/v1/projects/{project['id']}/resources/approve-all")
    assert repeated.status_code == 200
    assert repeated.json()["data"] == {"approved_count": 0, "resource_ids": []}


class EpisodeLLM:
    name = "test-episode-llm"

    async def generate_structured(self, prompt, schema_class: type[BaseModel], **_kwargs):
        episode_number = int(re.search(r"第 (\d+) 集", prompt).group(1))
        return schema_class.model_validate(
            {
                "episode_number": episode_number,
                "title": f"第{episode_number}集（重生成）",
                "synopsis": "新的开端",
                "core_conflict": "新的身份危机",
                "turning_point": "新的线索",
                "ending_hook": "新的门外来客",
                "scenes": [{"location": "医院"}],
                "script_text": "重生成后的第一集剧本",
            }
        )


@pytest.mark.asyncio
async def test_automation_run_generates_scripts_tasks_and_asset_candidates(client, test_session, monkeypatch):
    project = await _project(client)
    plan = (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans",
            json={"premise": "悬疑故事", "episode_count": 2},
        )
    ).json()["data"]

    async def get_llm(self):
        return AutomationLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_llm)
    monkeypatch.setattr("src.services.drama_asset_extraction_service.ProviderManager.get_llm", get_llm)
    response = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/automation-runs"
    )
    assert response.status_code == 200
    assert {episode["status"] for episode in response.json()["data"]["episodes"]} == {"approved"}
    tasks = (await client.get(f"/api/v1/tasks?project_id={project['id']}")).json()["data"]
    assert {task["detail"]["episode_number"] for task in tasks} == {1, 2}
    dialogue_lines = list(
        await test_session.scalars(
            select(DramaTaskDialogueLineModel)
            .join(DramaTaskShotModel, DramaTaskShotModel.id == DramaTaskDialogueLineModel.shot_id)
            .join(DramaTaskSceneModel, DramaTaskSceneModel.id == DramaTaskShotModel.scene_id)
            .where(DramaTaskSceneModel.task_id.in_([task["id"] for task in tasks]))
        )
    )
    assert {(line.speaker_name, line.text) for line in dialogue_lines} == {
        ("林夏", "我不能再等了。"),
        ("林夏", "门外是谁？"),
    }
    candidates = await client.get(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-candidates"
    )
    assert candidates.json()["data"][0]["name"] == "林夏"


@pytest.mark.asyncio
async def test_premise_draft_is_editable_and_does_not_create_season_plan(client, monkeypatch):
    project = await _project(client)

    async def get_llm(self):
        return PremiseLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_llm)
    response = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/premise-drafts",
        json={"topic": "历史悬疑", "episode_count": 8, "episode_duration_seconds": 90},
    )
    assert response.status_code == 200
    assert "冷宫史官" in response.json()["data"]["premise"]
    plan = await client.get(f"/api/v1/projects/{project['id']}/season-plans")
    assert plan.json()["data"] is None


@pytest.mark.asyncio
async def test_legacy_storyboard_auto_generates_character_dialogue_before_production(
    client, test_session, monkeypatch
):
    project = await _project(client)
    plan = (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans",
            json={"premise": "悬疑故事", "episode_count": 1},
        )
    ).json()["data"]
    confirmed = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "confirm_script", "expected_revision": plan["revision"]},
    )
    assert confirmed.status_code == 200

    async def legacy_llm(self):
        return LegacyScriptLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", legacy_llm)
    generated = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/script-generations"
    )
    assert generated.status_code == 200
    character = await client.post(
        f"/api/v1/projects/{project['id']}/characters",
        json={"name": "林夏", "voice_id": "zh-CN-XiaoxiaoNeural"},
    )
    assert character.status_code == 201
    assert (
        await client.post(
            f"/api/v1/projects/{project['id']}/characters/{character.json()['data']['id']}/approve"
        )
    ).status_code == 200
    task = (await client.get(f"/api/v1/tasks?project_id={project['id']}")).json()["data"][0]
    episode = await test_session.scalar(
        select(DramaSeasonEpisodeModel).where(DramaSeasonEpisodeModel.season_plan_id == plan["id"])
    )

    async def dialogue_llm(self):
        return DialogueFallbackLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", dialogue_llm)
    await DramaScriptService(test_session).ensure_task_storyboard(task["id"], episode)
    lines = list(
        await test_session.scalars(
            select(DramaTaskDialogueLineModel)
            .join(DramaTaskShotModel, DramaTaskShotModel.id == DramaTaskDialogueLineModel.shot_id)
            .join(DramaTaskSceneModel, DramaTaskSceneModel.id == DramaTaskShotModel.scene_id)
            .where(DramaTaskSceneModel.task_id == task["id"])
        )
    )
    assert [(line.speaker_name, line.text, line.character_id) for line in lines] == [
        ("林夏", "这枚钥匙就在这里。", character.json()["data"]["id"])
    ]


@pytest.mark.asyncio
async def test_spoken_character_without_voice_gets_editable_default_voice(
    client, test_session, monkeypatch
):
    project = await _project(client)
    plan = (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans",
            json={"premise": "悬疑故事", "episode_count": 2},
        )
    ).json()["data"]
    assert (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
            json={"action": "confirm_script", "expected_revision": plan["revision"]},
        )
    ).status_code == 200

    async def get_llm(self):
        return ScriptLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_llm)
    assert (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/script-generations"
        )
    ).status_code == 200
    character = await client.post(
        f"/api/v1/projects/{project['id']}/characters",
        json={"name": "林夏"},
    )
    assert character.status_code == 201
    character_id = character.json()["data"]["id"]
    assert (
        await client.post(f"/api/v1/projects/{project['id']}/characters/{character_id}/approve")
    ).status_code == 200

    task = (await client.get(f"/api/v1/tasks?project_id={project['id']}")).json()["data"][0]
    episode = await test_session.scalar(
        select(DramaSeasonEpisodeModel).where(DramaSeasonEpisodeModel.season_plan_id == plan["id"])
    )
    await DramaScriptService(test_session).ensure_task_storyboard(task["id"], episode)
    resource = await client.get(f"/api/v1/projects/{project['id']}/characters")
    assigned = resource.json()["data"][0]
    assert assigned["voice_id"]
    assert assigned["appearance_rules"]["voice_profile"]["auto_assigned"] is True
    line = await test_session.scalar(
        select(DramaTaskDialogueLineModel)
        .join(DramaTaskShotModel, DramaTaskShotModel.id == DramaTaskDialogueLineModel.shot_id)
        .join(DramaTaskSceneModel, DramaTaskSceneModel.id == DramaTaskShotModel.scene_id)
        .where(DramaTaskSceneModel.task_id == task["id"])
    )
    assert line.character_id == character_id


@pytest.mark.asyncio
async def test_generate_edit_and_approve_drama_episode(client, monkeypatch):
    project = await _project(client)
    plan = (
        await client.post(
            f"/api/v1/projects/{project['id']}/season-plans",
            json={"premise": "悬疑故事", "episode_count": 2},
        )
    ).json()["data"]
    ready = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/actions",
        json={"action": "confirm_script", "expected_revision": plan["revision"]},
    )
    assert ready.status_code == 200

    async def get_llm(self):
        return ScriptLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_llm)
    generated = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/script-generations"
    )
    assert generated.status_code == 200
    assert generated.json()["data"]["status"] == "completed"
    fetched = (await client.get(f"/api/v1/projects/{project['id']}/season-plans")).json()["data"]
    assert [episode["title"] for episode in fetched["episodes"]] == ["第一集", "第二集"]
    assert fetched["episodes"][1]["opening_continuity"] == "承接第 1 集钩子“门外来客”：升级"
    assert fetched["episodes"][1]["script_text"].startswith("【承接上一集钩子】")
    assert {episode["status"] for episode in fetched["episodes"]} == {"approved"}
    tasks = (await client.get(f"/api/v1/tasks?project_id={project['id']}")).json()["data"]
    assert {task["detail"]["episode_number"] for task in tasks} == {1, 2}
    assert {task["editorial_status"] for task in tasks} == {"approved"}
    assert {
        task["detail"]["continuity_data"]["core_conflict"] for task in tasks
    } == {"身份危机", "真相对决"}
    for task in tasks:
        storyboard = (await client.get(f"/api/v1/tasks/{task['id']}/drama-storyboard")).json()["data"]
        assert storyboard and storyboard[0]["approval_status"] == "approved"
        assert storyboard[0]["shots"] and storyboard[0]["shots"][0]["approval_status"] == "approved"
    quality = await client.get(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/quality-report"
    )
    assert not any(
        "剧本未确认" in issue or "字段不完整" in issue or "尚未创建生产任务" in issue
        for issue in quality.json()["data"]["issues"]
    )

    episode = fetched["episodes"][0]
    edited = await client.patch(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{episode['id']}",
        json={"title": "第一集（修改）", "expected_revision": episode["revision"]},
    )
    assert edited.status_code == 200
    revisions = await client.get(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{episode['id']}/revisions"
    )
    assert len(revisions.json()["data"]) == 1
    restored = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{episode['id']}/restore/{revisions.json()['data'][0]['id']}"
    )
    assert restored.status_code == 200
    assert restored.json()["data"]["status"] == "draft"
    async def get_episode_llm(self):
        return EpisodeLLM()

    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_episode_llm)
    regenerated = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{episode['id']}/regenerate",
        json={"scope": "current", "expected_revision": restored.json()["data"]["revision"]},
    )
    assert regenerated.status_code == 200
    assert regenerated.json()["data"]["title"] == "第1集（重生成）"
    assert regenerated.json()["data"]["status"] == "draft"
    approved = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{episode['id']}/approve"
    )
    assert approved.status_code == 200
    assert approved.json()["data"]["status"] == "approved"
    approve_all = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/approve-all"
    )
    assert approve_all.status_code == 200
    assert {episode["status"] for episode in approve_all.json()["data"]["episodes"]} == {"approved"}

    async def asset_llm(self):
        return AssetLLM()

    monkeypatch.setattr("src.services.drama_asset_extraction_service.ProviderManager.get_llm", asset_llm)
    extracted = await client.post(f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-extractions")
    assert extracted.status_code == 200
    assert extracted.json()["data"][0]["name"] == "林夏"
    candidates = await client.get(f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-candidates")
    assert len(candidates.json()["data"]) == 1
    candidate = candidates.json()["data"][0]
    assert candidate["linked_resource_id"] is None
    saved = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-candidates/{candidate['id']}/save"
    )
    assert saved.status_code == 200
    assert saved.json()["data"]["status"] == "pending_approval"
    approved_asset = await client.post(
        f"/api/v1/projects/{project['id']}/characters/{saved.json()['data']['linked_resource_id']}/approve"
    )
    assert approved_asset.status_code == 200
    assert (
        (await client.get(f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-candidates"))
        .json()["data"][0]["status"]
        == "approved"
    )
    current = (await client.get(f"/api/v1/projects/{project['id']}/season-plans")).json()["data"]
    invalidated = await client.patch(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{current['episodes'][0]['id']}",
        json={"title": "第一集（再次修改）", "expected_revision": current["episodes"][0]["revision"]},
    )
    assert invalidated.status_code == 200
    assert (
        (await client.get(f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/asset-candidates"))
        .json()["data"][0]["status"]
        == "draft"
    )
    quality = await client.get(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/quality-report"
    )
    assert quality.status_code == 200
    assert quality.json()["data"]["ready_for_delivery"] is False
    monkeypatch.setattr("src.services.drama_script_service.ProviderManager.get_llm", get_episode_llm)
    current = (await client.get(f"/api/v1/projects/{project['id']}/season-plans")).json()["data"]
    affected = await client.post(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{current['episodes'][0]['id']}/regenerate",
        json={"scope": "affected", "expected_revision": current["episodes"][0]["revision"]},
    )
    assert affected.status_code == 200
    refreshed = (await client.get(f"/api/v1/projects/{project['id']}/season-plans")).json()["data"]
    assert [episode["status"] for episode in refreshed["episodes"]] == ["draft", "draft"]
    impact = await client.get(
        f"/api/v1/projects/{project['id']}/season-plans/{plan['id']}/episodes/{refreshed['episodes'][0]['id']}/impact"
    )
    assert impact.json()["data"]["affected_episode_numbers"] == [1, 2]
