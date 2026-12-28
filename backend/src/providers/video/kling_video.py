from __future__ import annotations

import asyncio
import hashlib
import time

import httpx

from src.core.exceptions import ProviderException
from src.core.security import redact_sensitive_text
from src.providers.media_utils import output_dimensions
from src.providers.video.protocol import VideoResult


class KlingVideoProvider:
    """Kling 3.x asynchronous text/image-to-video provider."""

    name = "kling"
    DEFAULT_BASE_URL = "https://api-singapore.klingai.com"
    DEFAULT_MODEL = "kling-3.0"

    def __init__(self, api_key: str, base_url: str = DEFAULT_BASE_URL, model: str = DEFAULT_MODEL,
                 timeout: float = 60.0, generation_timeout: float = 1800.0,
                 poll_interval: float = 5.0, resolution: str = "720p", watermark: bool = False):
        self.api_key, self.base_url, self.model = str(api_key or "").strip(), base_url.rstrip("/"), str(model or self.DEFAULT_MODEL)
        self.timeout, self.generation_timeout = float(timeout), float(generation_timeout)
        self.poll_interval, self.resolution, self.watermark = max(0.5, float(poll_interval)), resolution, bool(watermark)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    @staticmethod
    def _public_url(value: str, label: str) -> str:
        if not value.startswith(("https://", "http://")):
            raise ProviderException("kling", f"可灵 {label} 必须是供应商可访问的 HTTPS/HTTP URL，不能使用本地文件或 data URL。")
        return value

    def _external_id(self, prompt: str, image_url: str | None, last_frame_url: str | None, aspect_ratio: str, duration: int) -> str:
        raw = "\n".join((self.model, prompt, image_url or "", last_frame_url or "", aspect_ratio, str(duration)))
        return f"trendlume-{hashlib.sha256(raw.encode()).hexdigest()[:32]}"

    async def generate_video(self, prompt: str, image_url: str | None = None, aspect_ratio: str = "9:16",
                             duration_seconds: float = 4.0, workflow: str | None = None, width: int | None = None,
                             height: int | None = None, last_frame_url: str | None = None,
                             reference_image_urls: list[str] | None = None) -> VideoResult:
        del workflow
        if not self.api_key:
            raise ProviderException(self.name, "可灵视频生成未配置 API Key。")
        if not prompt.strip():
            raise ProviderException(self.name, "视频生成提示词不能为空。")
        if reference_image_urls:
            raise ProviderException(self.name, "可灵当前接入未配置 Element ID，不能把额外参考图静默降级为文生视频。")
        if last_frame_url and not image_url:
            raise ProviderException(self.name, "可灵使用尾帧时必须同时提供首帧。")
        first = self._public_url(image_url, "首帧") if image_url else None
        last = self._public_url(last_frame_url, "尾帧") if last_frame_url else None
        duration = min(15, max(3, int(round(duration_seconds or 4))))
        ratio = aspect_ratio if aspect_ratio in {"9:16", "16:9", "1:1"} else "9:16"
        external_id = self._external_id(prompt, first, last, ratio, duration)
        try:
            async with httpx.AsyncClient(timeout=self.timeout, trust_env=False, follow_redirects=True) as client:
                task = await self._query(client, external_id)
                if task is None:
                    contents = [{"type": "prompt", "text": prompt}]
                    if first:
                        contents.append({"type": "first_frame", "url": first})
                    if last:
                        contents.append({"type": "last_frame", "url": last})
                    url = f"{self.base_url}/{'image-to-video' if first else 'text-to-video'}/{self.model}"
                    response = await client.post(url, headers=self._headers(), json={
                        "contents": contents, "settings": {"resolution": self.resolution, "aspect_ratio": ratio, "duration": duration, "audio": "off", "multi_shot": False},
                        "options": {"external_task_id": external_id, "watermark_info": {"enabled": self.watermark}},
                    })
                    body = self._body(response, "创建可灵视频任务")
                    task = body.get("data") or {}
                video_url = await self._wait(client, task, external_id)
                download = await client.get(video_url)
                if not download.is_success or not download.content:
                    raise ProviderException(self.name, f"下载可灵视频失败 HTTP {download.status_code}。")
                out_w, out_h = output_dimensions(ratio, width, height)
                return VideoResult(download.content, float(duration), out_w, out_h, "mp4", "video/mp4")
        except ProviderException:
            raise
        except httpx.TimeoutException as exc:
            raise ProviderException(self.name, "可灵视频请求超时；提交结果未知，请先查询失败节点再决定是否重试。") from exc
        except httpx.RequestError as exc:
            raise ProviderException(self.name, f"连接可灵视频服务失败（{type(exc).__name__}）。") from exc

    def _body(self, response: httpx.Response, action: str) -> dict:
        if not response.is_success:
            raise ProviderException(self.name, f"{action}失败 HTTP {response.status_code}: {redact_sensitive_text(response.text[:500])}")
        try:
            body = response.json()
        except ValueError as exc:
            raise ProviderException(self.name, f"{action}返回了无效 JSON。") from exc
        if body.get("code") not in (None, 0):
            raise ProviderException(self.name, f"{action}失败: {redact_sensitive_text(str(body.get('message') or body['code']))}")
        return body

    async def _query(self, client: httpx.AsyncClient, external_id: str) -> dict | None:
        body = self._body(await client.get(f"{self.base_url}/tasks", params={"external_task_ids": external_id}, headers=self._headers()), "查询可灵任务")
        data = body.get("data") or []
        return data[0] if isinstance(data, list) and data else None

    async def _wait(self, client: httpx.AsyncClient, task: dict, external_id: str) -> str:
        deadline = time.monotonic() + self.generation_timeout
        while True:
            status = str(task.get("status") or "").lower()
            if status == "succeeded":
                for output in task.get("outputs") or []:
                    if output.get("type") == "video" and output.get("url"):
                        return str(output["url"])
                raise ProviderException(self.name, "可灵任务成功但没有视频 URL。")
            if status == "failed":
                raise ProviderException(self.name, f"可灵视频任务失败: {task.get('message') or '未知错误'}")
            if time.monotonic() >= deadline:
                raise ProviderException(self.name, "可灵任务等待超时；请查询失败节点后显式重试或跳过。")
            await asyncio.sleep(self.poll_interval)
            task = await self._query(client, external_id) or task
