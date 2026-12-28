import pytest

from src.services.provider_manager import ProviderManager

pytestmark = pytest.mark.asyncio


async def project(client):
    response = await client.post(
        "/api/v1/projects",
        json={
            "name": "旧书店",
            "mode": "drama",
            "drama_profile": {"series_title": "旧书店"},
            "drama_style_guide": {},
        },
    )
    return "/api/v1/projects/" + response.json()["data"]["id"]


def entries():
    return {
        "characters": [{"name": "林晓", "description": "店员"}],
        "locations": [{"name": "书店", "description": "木质书架"}],
        "props": [{"name": "借书证", "description": "旧卡片"}],
    }


async def test_draft_is_read_only_and_numbered(client, monkeypatch):
    url = await project(client)
    await client.post(
        url + "/tasks", json={"title": "开端", "detail": {"type": "drama", "episode_number": 2}}
    )

    class Writer:
        async def generate_structured(self, prompt, schema, **kwargs):
            assert "旧书店" in prompt
            data = entries()
            data["characters"] *= 2
            return schema(
                **data,
                title="疑点",
                synopsis="发现借书证",
                core_conflict="真假难辨",
                ending_hook="谁的名字？",
            )

    async def model(self):
        return Writer()

    monkeypatch.setattr(ProviderManager, "get_llm", model)
    for body in [{"content": "  "}, {"content": "旧书店", "episode_number": 2}]:
        assert (await client.post(url + "/episode-drafts", json=body)).status_code == 422
    draft = (await client.post(url + "/episode-drafts", json={"content": "旧书店"})).json()["data"]
    assert draft["episode_number"] == 3 and len(draft["characters"]) == 1
    for group in entries():
        assert (await client.get(url + "/" + group)).json()["data"] == []


async def test_confirm_reuses_owned_resources_only(client):
    first, second = await project(client), await project(client)
    path = "/episode-drafts/confirm-resources"
    data = entries()
    ids = (await client.post(first + path, json=data)).json()["data"]
    data["characters"][0]["description"] = "更改"
    assert (await client.post(first + path, json=data)).json()["data"] == ids
    assert (await client.post(second + path, json=data)).json()["data"] != ids
    rows = (await client.get(first + "/characters")).json()["data"]
    assert (
        len(rows) == 1
        and rows[0]["description"] == "店员"
        and rows[0]["approval_status"] == "approved"
    )


async def test_pending_is_not_overwritten(client):
    url = await project(client)
    await client.post(url + "/props", json={"name": "借书证", "description": "原始草稿"})
    response = await client.post(url + "/episode-drafts/confirm-resources", json=entries())
    assert response.status_code == 409
    assert (await client.get(url + "/props")).json()["data"][0]["approval_status"] == "draft"
    assert (await client.get(url + "/characters")).json()["data"] == []
