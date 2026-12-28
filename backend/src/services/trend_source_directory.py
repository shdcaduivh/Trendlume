"""Persistent, allow-listed configuration for public trend sources."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import ValidationException
from src.models.provider_config import ProviderConfigModel
from src.schemas.trend import TrendSourceCatalogResponse, TrendSourceDirectoryUpdate

if TYPE_CHECKING:
    from src.services.trend_scheduler import TrendSourceRegistry

TREND_SOURCE_DIRECTORY_ID = "sys_trend_source_directory"


class TrendSourceDirectoryService:
    """Keep source enablement in a safe local allow-list, never arbitrary URLs."""

    def __init__(self, session: AsyncSession, registry: TrendSourceRegistry) -> None:
        self.session = session
        self.registry = registry

    async def list_catalog(self) -> list[TrendSourceCatalogResponse]:
        settings = await self._settings()
        configured = settings.get("sources", {})
        if not isinstance(configured, dict):
            configured = {}

        catalog: list[TrendSourceCatalogResponse] = []
        for default_order, key in enumerate(self.registry.registered_keys()):
            adapter = self.registry.resolve([key], [])[0]
            item = configured.get(key, {})
            item = item if isinstance(item, dict) else {}
            catalog.append(
                TrendSourceCatalogResponse(
                    source_key=key,
                    adapter_name=str(
                        getattr(adapter, "adapter_name", adapter.__class__.__name__)
                    ),
                    platform=str(getattr(adapter, "platform", "unknown")),
                    platform_label=str(
                        getattr(adapter, "label", getattr(adapter, "platform", "unknown"))
                    ),
                    primary_available=bool(getattr(adapter, "primary_url", None)),
                    fallback_available=bool(getattr(adapter, "fallback_available", False)),
                    enabled=bool(item.get("enabled", True)),
                    display_order=max(0, int(item.get("display_order", default_order))),
                )
            )
        return sorted(catalog, key=lambda item: (item.display_order, item.source_key))

    async def update_catalog(
        self, payload: TrendSourceDirectoryUpdate
    ) -> list[TrendSourceCatalogResponse]:
        registered = {key.casefold(): key for key in self.registry.registered_keys()}
        requested = [item.source_key.strip().casefold() for item in payload.sources]
        unknown = sorted({key for key in requested if key not in registered})
        if unknown:
            raise ValidationException(f"不支持的趋势来源：{', '.join(unknown)}。")
        if len(requested) != len(set(requested)):
            raise ValidationException("趋势来源配置不能包含重复来源。")

        model = await self.session.get(ProviderConfigModel, TREND_SOURCE_DIRECTORY_ID)
        current_config = dict(model.config) if model and isinstance(model.config, dict) else {}
        current_sources = current_config.get("sources", {})
        source_config = dict(current_sources) if isinstance(current_sources, dict) else {}
        for item in payload.sources:
            canonical = registered[item.source_key.strip().casefold()]
            source_config[canonical] = {
                "enabled": item.enabled,
                "display_order": item.display_order,
            }

        if model is None:
            model = ProviderConfigModel(
                id=TREND_SOURCE_DIRECTORY_ID,
                provider_type="system",
                provider_name="trend_source_directory",
                display_name="Trend Source Directory",
                enabled=False,
                is_default=False,
                config={"sources": source_config},
            )
            self.session.add(model)
        else:
            model.config = {**current_config, "sources": source_config}
        await self.session.commit()
        return await self.list_catalog()

    async def resolve_adapters(
        self, source_keys: Sequence[str], platforms: Sequence[str]
    ) -> list[Any]:
        catalog = await self.list_catalog()
        known = {item.source_key.casefold(): item for item in catalog}
        requested = {
            str(key).strip().casefold()
            for key in source_keys
            if str(key).strip() and str(key).strip().casefold() != "all"
        }
        unknown = sorted(requested - set(known))
        if unknown:
            raise ValidationException(f"不支持的趋势来源：{', '.join(unknown)}。")
        disabled = sorted(key for key in requested if not known[key].enabled)
        if disabled:
            raise ValidationException(f"趋势来源已禁用：{', '.join(disabled)}。")
        allowed = [item.source_key for item in catalog if item.enabled]
        return self.registry.resolve(sorted(requested) if requested else allowed, platforms)

    async def _settings(self) -> dict:
        model = await self.session.get(ProviderConfigModel, TREND_SOURCE_DIRECTORY_ID)
        return dict(model.config) if model and isinstance(model.config, dict) else {}
