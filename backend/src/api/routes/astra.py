import inspect
import tempfile
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import select

from src.api.dependencies import get_provider_manager
from src.core.exceptions import ValidationException
from src.core.security import secret_cipher
from src.domain.enums import AssetType
from src.models.asset import AssetModel
from src.models.provider_config import ProviderConfigModel
from src.providers.astra import MODEL, SPEECH, VOICES, Astra, data_image, run
from src.providers.astra_animation import FPS, Board, design, pcm_audio, render, review
from src.schemas.common import APIResponse
from src.services.asset_service import AssetService
from src.services.provider_manager import ProviderManager

router = APIRouter(prefix="/astra", tags=["Astra"])
Manager = Depends(get_provider_manager)
LABELS = {
    "llm": "导演",
    "video": "编程动画",
    "image": "图像工具",
    "search": "联网检索",
    "tts": "Realtime 配音",
}
REMOTE = {"search", "image", "tts"}


class Options(BaseModel):
    mode: Literal["api", "codex"] = "codex"
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    categories: list[Literal["llm", "video", "tts", "image", "search", "material"]]
    default_voice: str = "marin"
    style: str = Field(default="自然清晰", max_length=120)
    api_key: SecretStr | None = None
    clear_key: bool = False


async def credentials(manager, options):
    root = await manager.repo.get_by_name("system", "astra")
    key = options.api_key.get_secret_value().strip() if options.api_key else ""
    if not key and root and not options.clear_key:
        key = secret_cipher.decrypt_dict(root.credentials_encrypted).get("api_key", "")
        if root.has_credentials and not key:
            raise ValidationException("已保存的 Astra 凭据不可读，需重新填写或明确清除")
    active = set(options.categories)
    if active and (active & REMOTE or options.mode == "api") and not key:
        raise ValidationException("图像、检索、Realtime 配音及 API 模式需要 OpenAI API Key")
    if options.default_voice not in VOICES:
        raise ValidationException("不支持的音色")
    return root, {"api_key": key} if key else {}


@router.get("")
async def get_settings(manager: ProviderManager = Manager):
    root = await manager.repo.get_by_name("system", "astra")
    cfg = root.config if root else {}
    rows = await manager.list_providers()
    active = [
        p.provider_type for p in rows if p.provider_name == "astra" and p.enabled and p.is_default
    ]
    if cfg.get("rank"):
        active.append("material")
    return APIResponse(
        data=dict(
            mode=cfg.get("mode", "codex"),
            effort=cfg.get("effort", "medium"),
            default_voice=cfg.get("default_voice", "marin"),
            style=cfg.get("style", "自然清晰"),
            categories=active,
            has_key=bool(root and root.has_credentials),
            voices=VOICES,
            engines=[
                dict(id=p.id, name=p.display_name)
                for p in rows
                if p.provider_type == "video" and p.enabled and p.provider_name != "astra"
            ],
        )
    )


@router.post("/probe")
async def probe(options: Options, manager: ProviderManager = Manager):
    _, creds = await credentials(manager, options)
    director = Astra(options.model_dump(exclude={"api_key"}), creds)
    checks = []
    active = set(options.categories)
    if active - REMOTE:
        checks.append(await director.probe())
    if active & {"image", "search"} and (director.local or not checks):
        checks.append(await director.probe(True))
    if "tts" in active:
        checks.append(await director.probe("tts"))
    return APIResponse(data=checks or ["尚未选择能力"])


@router.put("")
async def save_settings(options: Options, manager: ProviderManager = Manager):
    root, creds = await credentials(manager, options)
    active = set(options.categories)
    if not root:
        root = await manager.repo.create(
            ProviderConfigModel(
                id="system_astra",
                provider_type="system",
                provider_name="astra",
                display_name="Astra",
                config={},
            )
        )
    previous = dict(root.config.get("previous", {}))
    cfg = options.model_dump(exclude={"categories", "api_key", "clear_key"})
    root.credentials_encrypted = secret_cipher.encrypt_dict(creds) if creds else None
    for kind, label in LABELS.items():
        row = await manager.repo.get_by_name(kind, "astra")
        if kind not in active:
            if row:
                restore = row.is_default
                row.enabled = row.is_default = False
                row.credentials_encrypted = None
                old = await manager.repo.get_by_id(previous.pop(kind, ""))
                if restore and old and old.enabled and old.provider_type == kind:
                    await manager.repo.set_default(old.id, kind)
            continue
        old = await manager.repo.get_default(kind)
        if old and old.provider_name != "astra":
            previous[kind] = old.id
        if not row:
            row = await manager.repo.create(
                ProviderConfigModel(
                    id=f"prov_{kind}_astra",
                    provider_type=kind,
                    provider_name="astra",
                    display_name=f"OpenAI · {label}",
                )
            )
        mode = "api" if kind in REMOTE else options.mode
        row.config = {**cfg, "mode": mode, "model": SPEECH if kind == "tts" else MODEL}
        row.credentials_encrypted = root.credentials_encrypted if mode == "api" else None
        manager._clear_last_test(row)
        await manager.repo.set_default(row.id, kind)
    root.config = {**cfg, "previous": previous, "rank": "material" in active}
    for row in await manager.list_providers("material"):
        updated = dict(row.config or {})
        if "material" in active:
            updated["astra_rank"] = {"mode": options.mode, "effort": options.effort}
        else:
            updated.pop("astra_rank", None)
        row.config = updated
    await manager.session.commit()
    return await get_settings(manager)


class Brief(BaseModel):
    use_codex_once: bool = False
    prompt: str = Field(min_length=1, max_length=3000)
    count: int = Field(default=3, ge=1, le=6)
    seconds: int = Field(default=12, ge=2, le=60)


class Production(BaseModel):
    board: Board
    seconds: int = Field(default=12, ge=2, le=60)
    ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    narration: bool = False
    music_id: str | None = None
    engine_id: str | None = None
    image_id: str | None = None
    consent: bool = False
    direction: str = Field(default="", max_length=1000)


class Audit(BaseModel):
    use_codex_once: bool = False
    video_id: str
    brief: str = Field(min_length=1, max_length=3000)
    consent: bool = False
    revise: bool = False
    count: int = Field(default=3, ge=1, le=6)
    seconds: int = Field(default=12, ge=2, le=60)


async def director(manager, use_codex_once):
    if use_codex_once:
        return Astra({"mode": "codex", "effort": "low"}, {})
    row = await manager.repo.get_by_name("llm", "astra")
    if not row or not row.enabled or not row.is_default:
        raise ValidationException("请先保存并启用 Astra 语言模型")
    return await manager.get_llm(row.id)


@router.post("/plan")
async def plan(brief: Brief, manager: ProviderManager = Manager):
    model = await director(manager, brief.use_codex_once)
    await manager.session.rollback()
    return APIResponse(data=await design(model, brief.prompt, brief.count, brief.seconds))


@router.get("/assets")
async def assets(manager: ProviderManager = Manager):
    items = []
    for kind in ("bgm", "audio", "image", "video"):
        rows = await manager.session.execute(
            select(AssetModel.id, AssetModel.asset_type, AssetModel.file_name)
            .where(AssetModel.asset_type == kind)
            .order_by(AssetModel.created_at.desc())
            .limit(80)
        )
        items.extend(dict(id=r.id, kind=r.asset_type, name=r.file_name) for r in rows)
    return APIResponse(data=items)


async def asset_path(service, asset_id, kinds, limit):
    item = await service.asset_repo.get_by_id(asset_id)
    if not item or item.asset_type not in kinds:
        raise ValidationException("素材不存在或类型不匹配")
    path = service.storage.get_path(item.file_path)
    if not path.is_file() or path.stat().st_size > limit:
        raise ValidationException(f"素材不可用或超过 {limit // 1000000} MB")
    return path


@router.post("/review")
async def inspect_movie(request: Audit, manager: ProviderManager = Manager):
    if not request.consent:
        raise ValidationException("请确认可向模型发送成片抽帧")
    model = await director(manager, request.use_codex_once)
    path = await asset_path(AssetService(manager.session), request.video_id, {"video"}, 100_000_000)
    asset = await manager.session.get(AssetModel, request.video_id)
    meta = asset.metadata_json or {}
    counts = []
    if meta.get("engine") == "canvas":
        for index, shot in enumerate(meta.get("board", {}).get("shots", []), start=1):
            counts.append(
                f"第 {index} 镜标题 {len(shot['title'])} 字符，台词 {len(shot['line'])} 字符"
            )
    await manager.session.rollback()
    result, report, warning = await review(model, path.read_bytes(), request.brief)
    revised = None
    if request.revise and not result.passed:
        revised = await design(
            model,
            request.brief + "\n根据抽检建议修订：" + result.feedback,
            request.count,
            request.seconds,
        )
    return APIResponse(
        data={
            **result.model_dump(),
            "revised": revised,
            "checks": [report, *counts],
            "track_warning": warning,
        }
    )


async def mix_music(video, path):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "clip.mp4"
        src.write_bytes(video)
        dest = Path(tmp) / "mixed.mp4"
        has_voice = await run(
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "a",
            "-show_entries",
            "stream=index",
            "-of",
            "csv=p=0",
            str(src),
        )
        filters = "[1:a]volume=0.14[m]"
        if has_voice:
            filters += ";[0:a][m]amix=inputs=2:duration=first:normalize=0[out]"
        await run(
            "ffmpeg",
            "-v",
            "error",
            "-i",
            str(src),
            "-stream_loop",
            "-1",
            "-protocol_whitelist",
            "file",
            "-i",
            str(path),
            "-filter_complex",
            filters,
            "-map",
            "0:v",
            "-map",
            "[out]" if has_voice else "[m]",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-shortest",
            "-t",
            "60",
            str(dest),
        )
        return dest.read_bytes()


@router.post("/produce")
async def produce(req: Production, manager: ProviderManager = Manager):
    service = AssetService(manager.session)
    music = (
        await asset_path(service, req.music_id, {"bgm", "audio"}, 40_000_000)
        if req.music_id
        else None
    )
    image = await asset_path(service, req.image_id, {"image"}, 10_000_000) if req.image_id else None
    shots = req.board.shots
    engine = None
    if req.engine_id:
        if not req.consent or len(shots) != 1 or req.seconds > 15:
            raise ValidationException("外部视频需确认素材授权，限单镜头且不超过 15 秒")
        engine = await manager.get_video(req.engine_id)
        if engine.name == "astra":
            raise ValidationException("请选择独立视频生成服务")
        params = inspect.signature(engine.generate_video).parameters
        if req.narration and "audio_urls" not in params:
            raise ValidationException("该引擎不支持音频驱动，无法保证口型同步")
        if image and "image_url" not in params:
            raise ValidationException("该引擎不支持首帧输入")
    tts = await manager.get_tts() if req.narration else None
    voice = await manager.get_default_tts_voice() if tts else None
    await manager.session.rollback()
    with tempfile.TemporaryDirectory() as tmp:
        audio = bytearray()
        speech = None
        for i, shot in enumerate(shots):
            if tts:
                speech = await tts.synthesize(shot.line, voice_id=voice)
                pcm = await pcm_audio(speech.audio_bytes)
                end = int(req.seconds * FPS * (i + 1) / len(shots)) * 2000
                if not pcm or len(pcm) + len(audio) > end:
                    raise ValidationException(f"第 {i + 1} 镜配音无效或过长，请缩短台词或延长时长")
                audio.extend(pcm)
                audio.extend(bytes(end - len(audio)))
        if engine:
            kwargs = {}
            if image:
                kwargs["image_url"] = str(image)
            if speech:
                ref = Path(tmp) / "voice.wav"
                ref.write_bytes(
                    await run(
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "s16le",
                        "-ar",
                        "24000",
                        "-ac",
                        "1",
                        "-i",
                        "pipe:0",
                        "-f",
                        "wav",
                        "pipe:1",
                        data=bytes(audio),
                    )
                )
                kwargs["audio_urls"] = [str(ref)]
            movie = await engine.generate_video(
                prompt=f"{req.direction} {shots[0].title}。台词：{shots[0].line}",
                aspect_ratio=req.ratio,
                duration_seconds=req.seconds,
                **kwargs,
            )
        else:
            w, h = {"9:16": (720, 1280), "16:9": (1280, 720), "1:1": (720, 720)}[req.ratio]
            movie = await render(
                req.board, req.seconds, w, h, bytes(audio), data_image(image) if image else None
            )
        if not movie.video_bytes or movie.format != "mp4":
            raise ValidationException("视频服务未返回 MP4")
        raw = await mix_music(movie.video_bytes, music) if music else movie.video_bytes
        asset = await service.save_asset(
            raw,
            "Astra-" + uuid4().hex[:8] + ".mp4",
            "video/mp4",
            AssetType.VIDEO,
            duration_seconds=movie.duration_seconds,
            width=movie.width,
            height=movie.height,
            metadata={
                "engine": engine.name if engine else "canvas",
                "board": req.board.model_dump(),
                "ai_voice": bool(tts),
            },
        )
        result = {"id": asset.id, "url": service.storage.get_url(asset.file_path)}
        await manager.session.commit()
        return APIResponse(data=result)
