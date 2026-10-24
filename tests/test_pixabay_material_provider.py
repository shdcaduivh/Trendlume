from __future__ import annotations

from pathlib import Path

import pytest

from src.providers.materials.pixabay import PixabayVideoProvider
from src.providers.materials.protocol import MaterialDownload


@pytest.mark.asyncio
async def test_pixabay_search_uses_api_key_and_selects_matching_rendition():
    provider = PixabayVideoProvider(api_key="pixabay-key", locale="zh")
    calls: list[dict] = []

    async def get_json(url, *, params=None, headers=None):
        calls.append({"url": url, "params": params, "headers": headers})
        return {
            "hits": [
                {
                    "id": 123,
                    "tags": "city, night",
                    "duration": 8,
                    "pageURL": "https://pixabay.com/videos/id-123/",
                    "user": "creator",
                    "user_id": 9,
                    "videos": {
                        "landscape": {"url": "https://cdn.pixabay.com/video/landscape.mp4", "width": 1280, "height": 720},
                        "portrait": {"url": "https://cdn.pixabay.com/video/portrait.mp4", "width": 720, "height": 1280},
                    },
                }
            ]
        }

    provider.get_json = get_json  # type: ignore[method-assign]
    candidates = await provider.search("城市夜景", aspect_ratio="9:16", limit=1)

    assert calls[0]["url"] == "https://pixabay.com/api/videos/"
    assert calls[0]["params"] == {"key": "pixabay-key", "q": "城市夜景", "lang": "zh", "per_page": 3}
    assert candidates[0].provider == "pixabay"
    assert candidates[0].width == 720
    assert candidates[0].height == 1280
    assert candidates[0].source_page_url == "https://pixabay.com/videos/id-123/"


@pytest.mark.asyncio
async def test_pixabay_download_resolves_video_by_id(tmp_path: Path):
    provider = PixabayVideoProvider(api_key="pixabay-key")

    async def get_json(url, *, params=None, headers=None):
        assert params == {"key": "pixabay-key", "id": "123"}
        return {"hits": [{"id": 123, "videos": {"large": {"url": "https://cdn.pixabay.com/video/clip.mp4", "width": 1920, "height": 1080}}}]}

    async def download_url(url, destination, file_name):
        assert url == "https://cdn.pixabay.com/video/clip.mp4"
        return MaterialDownload(file_path=destination, file_name=file_name, size_bytes=42)

    provider.get_json = get_json  # type: ignore[method-assign]
    provider.download_url = download_url  # type: ignore[method-assign]
    result = await provider.download("123", aspect_ratio="16:9", destination=tmp_path / "clip.mp4")

    assert result.file_name == "pixabay-123.mp4"
    assert result.size_bytes == 42
