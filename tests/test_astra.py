import pytest

from src.core.exceptions import ValidationException
from src.providers.astra import MODEL, Astra
from src.services.provider_manager import ProviderManager

URL = "/api/v1/astra"


async def test_config(client, test_session):
    assert (await client.get(URL)).status_code == 200
    payload = dict(mode="codex", categories=["llm", "video"], effort="low")
    assert (await client.put(URL, json=payload)).status_code == 200
    manager = ProviderManager(test_session)
    assert isinstance(await manager.get_llm(), Astra)
    assert (await manager.get_video()).name == "astra"
    assert (await manager.get_tts()).name != "astra"
    assert (await client.put(URL, json={**payload, "categories": ["image"]})).status_code == 422
    assert (await manager.get_llm()).model == MODEL


async def test_responses(monkeypatch):
    a = Astra({"mode": "api"}, {"api_key": "private"})

    async def send(payload):
        assert payload["model"] == MODEL and payload["store"] is False
        return {"output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]}

    monkeypatch.setattr(a, "send", send)
    assert await a.generate_text("hello") == "ok"
    with pytest.raises(ValidationException):
        await Astra({"mode": "codex"}, {}).search("missing")


async def test_local_movie():
    from src.providers.astra_animation import Board, Shot, render, sample_frames

    board = Board(
        shots=[Shot(title="示例", line="欢迎来到影棚", visual="presenter", color="#61e8bf")]
    )
    movie = await render(board, 1, 360, 640, bytes(48000))
    assert movie.video_bytes[4:8] == b"ftyp"
    frames, streams = await sample_frames(movie.video_bytes)
    assert len(frames) == 6 and len(streams) == 2


async def test_restore_and_secrets(client, test_session):
    from src.providers.astra import Astra

    manager = ProviderManager(test_session)
    llm = (await manager.repo.get_default("llm")).id
    payload = dict(
        mode="api",
        api_key="private-astra-secret",
        categories=["llm", "search", "video", "image", "tts", "material"],
    )
    saved = await client.put(URL, json=payload)
    assert saved.status_code == 200 and saved.json()["data"]["has_key"]
    assert payload["api_key"] not in saved.text
    assert payload["api_key"] not in (await client.get("/api/v1/providers")).text
    assert all(
        isinstance(x, Astra)
        for x in [
            await manager.get_llm(),
            await manager.get_tts(),
            await manager.get_image(),
            await manager.get_search(),
        ]
    )
    snapshot = await manager.capture_snapshot()
    assert payload["api_key"] not in str(snapshot)
    assert snapshot["material"]["config"]["astra_rank"]["mode"] == "api"
    saved = await client.put(URL, json={"categories": [], "clear_key": True})
    assert saved.status_code == 200 and not saved.json()["data"]["has_key"]
    assert (await manager.repo.get_default("llm")).id == llm
    assert not (await manager.repo.get_by_name("tts", "astra")).has_credentials
    assert "astra_rank" not in (await manager.repo.get_default("material")).config


async def test_search_and_image(monkeypatch):
    import base64
    import struct

    a = Astra({"mode": "api"}, {"api_key": "example"})
    raw = b"\x89PNG\r\n\x1a\n" + bytes(8) + struct.pack(">II", 240, 160)

    async def send(p):
        if p["tools"][0]["type"] == "image_generation":
            return {
                "output": [
                    {"type": "image_generation_call", "result": base64.b64encode(raw).decode()}
                ]
            }
        assert p["tool_choice"] == {"type": "web_search"}
        citation = {
            "type": "url_citation",
            "url": "https://example.org",
            "title": "Source",
            "start_index": 4,
        }
        return {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": "test", "annotations": [citation, citation]}
                    ],
                }
            ]
        }

    monkeypatch.setattr(a, "send", send)
    results = await a.search("test")
    assert len(results) == 1 and results[0].snippet == "test"
    assert (await a.generate_image("test")).width == 240


async def test_consent(client):
    shot = dict(title="title", line="text", visual="orbit", color="#33aacc")
    response = await client.post(
        URL + "/produce", json=dict(board=dict(shots=[shot]), engine_id="external")
    )
    assert response.status_code == 422 and "授权" in response.text
    response = await client.post(URL + "/review", json=dict(video_id="video", brief="demo"))
    assert response.status_code == 422 and "抽帧" in response.text


async def test_material_ranking():
    from types import SimpleNamespace

    from src.providers.astra import RankedMaterials
    from src.providers.materials.protocol import MaterialCandidate

    async def candidates(request):
        return [MaterialCandidate("source", str(i), "title") for i in range(3)]

    async def rank(*args):
        return '[2,2,999,"new",0]'

    wrapper = RankedMaterials(
        SimpleNamespace(cache_fingerprint={}, search_videos=candidates),
        SimpleNamespace(local=True, effort="low", generate_text=rank),
    )
    assert [
        c.external_id for c in await wrapper.search_videos(SimpleNamespace(keyword="demo"))
    ] == ["2", "0", "1"]


async def test_audio(monkeypatch):
    import base64
    import json

    from src.providers import astra

    class Stream:
        def __init__(self):
            self.events = iter(
                [
                    {
                        "type": "response.output_audio.delta",
                        "delta": base64.b64encode(bytes(48000)).decode(),
                    },
                    {"type": "response.done", "response": {"status": "completed"}},
                ]
            )

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def send(self, payload):
            assert json.loads(payload)["response"]["audio"]["output"]["voice"] == "marin"

        async def recv(self):
            return json.dumps(next(self.events))

    monkeypatch.setattr(astra, "connect", lambda *a, **kw: Stream())
    result = await Astra({}, {"api_key": "example"}).synthesize("test")
    assert result.duration_seconds == 1 and result.audio_bytes.startswith(b"ID3")


def test_track_report():
    from src.providers.astra_animation import track_report

    video = {"codec_type": "video", "start_time": "0", "duration": "6"}
    audio = {"codec_type": "audio", "start_time": "0.01", "duration": "5.98"}
    assert not track_report([audio, video])[1]
    assert track_report([video, {**audio, "duration": "5"}])[1]
    assert "未检测" in track_report([video])[0]


def test_dynamic_product_video_uses_product_image():
    from src.domain.production_recipes import MediaStrategy, compile_production_plan

    options = {"recipe_id": "commerce_dynamic_demo", "content_mode": "generated_video"}
    plan = compile_production_plan(
        "commerce", options, [{"id": "shot"}], default_reference_asset_ids=["product"]
    )
    assert plan.scene_plans["shot"].strategy == MediaStrategy.IMAGE_TO_VIDEO
    assert plan.scene_plans["shot"].reference_asset_ids == ["product"]
    with pytest.raises(ValidationException):
        compile_production_plan(
            "commerce", {**options, "recipe_id": "commerce_product_showcase"}, [{"id": "shot"}]
        )
