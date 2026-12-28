from __future__ import annotations

import httpx
import pytest

from src.providers.video.kling_video import KlingVideoProvider


@pytest.mark.asyncio
async def test_kling_reuses_external_task_and_downloads_video(monkeypatch):
    calls = []

    class Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def get(self, url, **kwargs):
            calls.append(("get", url, kwargs))
            if url.endswith("/tasks"):
                return httpx.Response(200, json={"code": 0, "data": [{"status": "succeeded", "outputs": [{"type": "video", "url": "https://cdn.example/video.mp4"}]}]})
            return httpx.Response(200, content=b"mp4")
        async def post(self, url, **kwargs):
            raise AssertionError("existing external task must be reused")

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: Client())
    result = await KlingVideoProvider(api_key="key").generate_video("motion", aspect_ratio="9:16")
    assert result.video_bytes == b"mp4"
    assert not any(kind == "post" for kind, *_ in calls)


@pytest.mark.asyncio
async def test_kling_rejects_non_public_reference_before_submission():
    with pytest.raises(Exception, match="本地文件或 data URL"):
        await KlingVideoProvider(api_key="key").generate_video("motion", image_url="/tmp/frame.png")
