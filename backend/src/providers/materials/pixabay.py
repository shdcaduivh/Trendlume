from __future__ import annotations

from pathlib import Path

from src.core.exceptions import ProviderException
from src.providers.materials._http import StockVideoProvider, safe_pixabay_page_url
from src.providers.materials.protocol import MaterialCandidate, MaterialDownload


class PixabayVideoProvider(StockVideoProvider):
    """Pixabay stock-video search and bounded MP4 import adapter."""

    name = "pixabay"
    cache_version = 1
    API_URL = "https://pixabay.com/api/videos/"
    api_hosts = frozenset({"pixabay.com"})
    download_hosts = frozenset({"cdn.pixabay.com"})
    service_label = "Pixabay"

    @property
    def cache_fingerprint(self) -> dict[str, object]:
        return {"provider": self.name, "version": self.cache_version, "locale": self.locale, "size": self.size}

    @property
    def headers(self) -> dict[str, str]:
        return {}

    def _params(self, **values: object) -> dict[str, object]:
        return {"key": self.require_key(), **values}

    @staticmethod
    def _renditions(item: dict) -> list[dict]:
        videos = item.get("videos") if isinstance(item.get("videos"), dict) else {}
        return [
            {"link": value.get("url"), "width": value.get("width"), "height": value.get("height"), "file_type": "video/mp4"}
            for value in videos.values()
            if isinstance(value, dict)
        ]

    async def search(self, keyword: str, aspect_ratio: str = "9:16", min_duration_seconds: float = 0.0, limit: int = 20, *, target_width: int | None = None, target_height: int | None = None) -> list[MaterialCandidate]:
        if aspect_ratio not in {"9:16", "16:9", "1:1"}:
            raise ProviderException(self.name, f"不支持的画幅比例: {aspect_ratio}")
        body = await self.get_json(
            self.API_URL,
            params=self._params(
                q=keyword.strip(),
                lang=self.locale.split("-", 1)[0].lower(),
                per_page=max(3, min(200, int(limit))),
            ),
            headers=self.headers,
        )
        candidates: list[MaterialCandidate] = []
        for item in body.get("hits") or []:
            if not isinstance(item, dict):
                continue
            external_id = str(item.get("id") or "").strip()
            if not external_id.isdigit():
                continue
            rendition = self.pick_rendition(self._renditions(item), aspect_ratio, min_short_edge=720, target_width=target_width, target_height=target_height)
            try:
                duration = float(item.get("duration") or 0)
            except (TypeError, ValueError):
                duration = 0.0
            if duration < float(min_duration_seconds or 0) or not rendition:
                continue
            page_url = safe_pixabay_page_url(item.get("pageURL") or f"https://pixabay.com/videos/id-{external_id}/")
            author = str(item.get("user") or "").strip() or None
            user_id = str(item.get("user_id") or "").strip()
            author_url = safe_pixabay_page_url(f"https://pixabay.com/users/{author}-{user_id}/" if author and user_id else None, author=True)
            candidates.append(MaterialCandidate(provider=self.name, external_id=external_id, title=str(item.get("tags") or f"Pixabay {external_id}"), source_page_url=page_url, author=author, author_url=author_url, duration_seconds=duration, width=rendition.get("width"), height=rendition.get("height")))
        return candidates

    async def search_videos(self, request) -> list[MaterialCandidate]:
        return await self.search(request.keyword, request.aspect_ratio, request.min_duration_seconds, request.limit, target_width=getattr(request, "target_width", None), target_height=getattr(request, "target_height", None))

    async def download(self, external_id: str, aspect_ratio: str = "9:16", destination: Path | None = None) -> MaterialDownload:
        if destination is None:
            raise ProviderException(self.name, "在线素材下载需要提供临时文件路径。")
        if not str(external_id).isdigit():
            raise ProviderException(self.name, "缺少 Pixabay 素材 ID。")
        body = await self.get_json(self.API_URL, params=self._params(id=str(external_id)), headers=self.headers)
        item = next((value for value in body.get("hits") or [] if isinstance(value, dict) and str(value.get("id")) == str(external_id)), None)
        rendition = self.pick_rendition(self._renditions(item or {}), aspect_ratio, min_short_edge=720)
        if not rendition:
            raise ProviderException(self.name, "Pixabay 未返回符合画幅和清晰度要求的 MP4。")
        return await self.download_url(str(rendition["link"]), destination, f"pixabay-{external_id}.mp4")

    async def preview_url(self, external_id: str, aspect_ratio: str = "9:16") -> str:
        external_id = str(external_id).strip()
        if not external_id.isdigit():
            raise ProviderException(self.name, "缺少 Pixabay 素材 ID。")
        body = await self.get_json(self.API_URL, params=self._params(id=external_id), headers=self.headers)
        item = next(
            (value for value in body.get("hits") or [] if isinstance(value, dict) and str(value.get("id")) == external_id),
            None,
        )
        rendition = self.pick_rendition(self._renditions(item or {}), aspect_ratio, min_short_edge=720)
        if not rendition:
            raise ProviderException(self.name, "Pixabay 未返回可播放的 MP4 预览。")
        return self._allow_download_url(str(rendition.get("link") or ""))
