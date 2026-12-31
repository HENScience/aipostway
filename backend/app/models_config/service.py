from __future__ import annotations

import ipaddress
import time
import uuid
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ServiceUnavailableError, UpstreamError
from app.core.logging import get_logger
from app.core.redis import CACHE_TTL_KEY_STATE, CACHE_TTL_MODEL_CATALOG, cache
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models import Agent, ModelCatalog, Provider, ProviderKey
from app.models_config.model_specs import (
    SOURCE_DEFAULT, SOURCE_MANUAL, ModelSpec, resolve_model_spec,
)
from app.models_config.repository import ModelsRepository
from app.models_config.schemas import (
    ModelCreate, ModelDetectOut, ModelDetectRequest, ModelUpdate, ProviderCreate, ProviderKeyCreate,
)
from app.shared.deps import Principal

logger = get_logger("aipostway.models")


def validate_endpoint(url: str, *, allow_private: bool = False) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ConflictError("厂商 Base URL 必须是合法的 http/https 地址")
    if get_settings().env == "production" and not allow_private:
        try:
            ip = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            return
        if ip.is_private or ip.is_loopback or ip.is_link_local:
            raise ForbiddenError("生产环境禁止配置内网或回环地址作为模型端点")


class ModelsService:
    def __init__(self, repo: ModelsRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal, perm: str) -> None:
        if not principal.has(perm):
            raise ForbiddenError()

    async def list_providers(self, principal: Principal) -> list[dict]:
        self._check(principal, "model:read")
        providers = await self.repo.list_providers()
        all_models = await self.repo.get_models()
        result = []
        for p in providers:
            keys = await self.repo.get_keys(p.id)
            result.append(
                {
                    "id": p.id,
                    "name": p.name,
                    "base_url": p.base_url,
                    "protocol": p.protocol,
                    "status": p.status,
                    "keys": [
                        {
                            "id": k.id,
                            "masked_key": k.masked_key,
                            "weight": k.weight,
                            "status": k.status,
                            "fail_count": k.fail_count,
                            "last_used_at": k.last_used_at.isoformat() if k.last_used_at else None,
                        }
                        for k in keys
                    ],
                    "models": [
                        {
                            "id": m.id,
                            "provider_id": m.provider_id,
                            "model_name": m.model_name,
                            "display_name": m.display_name,
                            "context_length": m.context_length,
                            "max_output_tokens": m.max_output_tokens,
                            "context_source": m.context_source,
                            "output_source": m.output_source,
                            "input_price_per_1k": m.input_price_per_1k,
                            "output_price_per_1k": m.output_price_per_1k,
                            "is_default": m.is_default,
                            "enabled": m.enabled,
                        }
                        for m in all_models
                        if m.provider_id == p.id
                    ],
                }
            )
        return result

    async def create_provider(self, body: ProviderCreate, principal: Principal) -> Provider:
        self._check(principal, "model:configure")
        validate_endpoint(body.base_url)
        provider = Provider(
            org_id=principal.org_id,
            name=body.name,
            base_url=body.base_url.rstrip("/"),
            protocol=body.protocol,
            config_json=body.config_json,
        )
        await self.repo.save(provider)
        await cache.delete("aipostway:cache:model_catalog")
        return provider

    async def add_key(self, provider_id: str, body: ProviderKeyCreate, principal: Principal) -> ProviderKey:
        self._check(principal, "model:configure")
        provider = await self.repo.get_provider(provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        key = ProviderKey(
            provider_id=provider_id,
            encrypted_key=encrypt_secret(body.api_key),
            masked_key=mask_secret(body.api_key),
            weight=body.weight,
        )
        await self.repo.save(key)
        await cache.delete(f"aipostway:key_state:{provider_id}")
        return key

    async def set_key_status(self, key_id: str, status: str, principal: Principal) -> None:
        self._check(principal, "model:configure")
        key = await self.repo.db.get(ProviderKey, key_id)
        if not key:
            raise NotFoundError("密钥不存在")
        key.status = status
        key.fail_count = 0
        key.cooling_until = None
        await self.repo.db.commit()
        await cache.delete(f"aipostway:key_state:{key.provider_id}")

    async def delete_key(self, key_id: str, principal: Principal) -> None:
        self._check(principal, "model:configure")
        key = await self.repo.db.get(ProviderKey, key_id)
        if not key:
            raise NotFoundError("密钥不存在")
        key.is_deleted = True
        await self.repo.db.commit()
        await cache.delete(f"aipostway:key_state:{key.provider_id}")

    async def pick_key(self, provider_id: str) -> ProviderKey:
        cache_key = f"aipostway:key_state:{provider_id}"
        cached = await cache.get(cache_key)
        keys = await self.repo.healthy_keys(provider_id)
        if not keys:
            provider = await self.repo.get_provider(provider_id)
            name = provider.name if provider else provider_id
            raise ServiceUnavailableError(f"厂商「{name}」暂无可用 API Key，请检查密钥状态或配额")
        cursor = int(cached or "0")
        weighted: list[ProviderKey] = []
        for k in keys:
            weighted.extend([k] * k.weight)
        chosen = weighted[cursor % len(weighted)]
        await cache.set(cache_key, str(cursor + 1), ttl=CACHE_TTL_KEY_STATE)
        return chosen

    @staticmethod
    def _remote_headers(provider: Provider, api_key: str) -> dict[str, str]:
        return (
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
            if provider.protocol == "anthropic"
            else {"Authorization": f"Bearer {api_key}"}
        )

    async def _fetch_remote_model_items(self, provider: Provider, api_key: str) -> list[dict]:
        url = provider.base_url.rstrip("/") + "/models"
        timeout = get_settings().upstream_timeout_seconds
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=self._remote_headers(provider, api_key))
        if resp.status_code in (401, 403):
            raise UpstreamError("厂商密钥鉴权失败，请检查 API Key", code="MODEL_KEY_INVALID")
        if resp.status_code >= 400:
            raise UpstreamError(f"拉取模型列表失败（上游返回 {resp.status_code}）")
        data = resp.json()
        items = data.get("data", data.get("models", [])) if isinstance(data, dict) else data
        out: list[dict] = []
        for item in items or []:
            if isinstance(item, dict) and item.get("id"):
                out.append(item)
            elif isinstance(item, str):
                out.append({"id": item})
        return out

    async def _fetch_model_item_detail(self, provider: Provider, api_key: str, model_name: str) -> dict | None:
        url = provider.base_url.rstrip("/") + "/models/" + quote(model_name, safe="")
        try:
            async with httpx.AsyncClient(timeout=min(get_settings().upstream_timeout_seconds, 10)) as client:
                resp = await client.get(url, headers=self._remote_headers(provider, api_key))
            if resp.status_code < 400:
                data = resp.json()
                if isinstance(data, dict) and data.get("id"):
                    return data
        except (httpx.HTTPError, ValueError):
            pass
        return None

    async def _resolve_for_provider(self, provider: Provider, model_name: str) -> ModelSpec:
        item: dict | None = None
        try:
            key = await self.pick_key(provider.id)
            api_key = decrypt_secret(key.encrypted_key)
        except ServiceUnavailableError:
            api_key = None
        if api_key:
            try:
                items = await self._fetch_remote_model_items(provider, api_key)
                item = next((m for m in items if m.get("id") == model_name), None)
            except UpstreamError:
                items = []
            if item is None:
                item = await self._fetch_model_item_detail(provider, api_key, model_name)
        return resolve_model_spec(model_name, item, provider.config_json)

    async def detect_model_spec(self, body: ModelDetectRequest, principal: Principal) -> ModelDetectOut:
        self._check(principal, "model:read")
        provider = await self.repo.get_provider(body.provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        spec = await self._resolve_for_provider(provider, body.model_name)
        return ModelDetectOut(
            context_length=spec.context_length,
            max_output_tokens=spec.max_output_tokens,
            context_source=spec.context_source,
            output_source=spec.output_source,
        )

    async def sync_models(self, provider_id: str, principal: Principal) -> list[ModelCatalog]:
        self._check(principal, "model:configure")
        provider = await self.repo.get_provider(provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        key = await self.pick_key(provider_id)
        items = await self._fetch_remote_model_items(provider, decrypt_secret(key.encrypted_key))
        existing = {m.model_name: m for m in await self.repo.get_models(provider_id)}
        s = get_settings()
        saved = []
        for item in items:
            name = item["id"]
            spec = resolve_model_spec(name, item, provider.config_json)
            if name in existing:
                model = existing[name]
                # 按上游/内置规格校准非手工设置的长度；不覆盖用户手动设置的值
                for field, value, source_field, source, default_val in (
                    ("context_length", spec.context_length, "context_source", spec.context_source, s.default_context_length),
                    ("max_output_tokens", spec.max_output_tokens, "output_source", spec.output_source, s.default_max_output_tokens),
                ):
                    if getattr(model, source_field) == SOURCE_MANUAL:
                        continue
                    if getattr(model, field) == value:
                        continue
                    if source == SOURCE_DEFAULT and getattr(model, field) != default_val:
                        continue
                    setattr(model, field, value)
                    setattr(model, source_field, source)
                await self.repo.save(model)
                saved.append(model)
                continue
            model = ModelCatalog(
                provider_id=provider_id,
                model_name=name,
                display_name=name,
                context_length=spec.context_length,
                max_output_tokens=spec.max_output_tokens,
                context_source=spec.context_source,
                output_source=spec.output_source,
                input_price_per_1k=float(provider.config_json.get("input_price_per_1k", 0.0)),
                output_price_per_1k=float(provider.config_json.get("output_price_per_1k", 0.0)),
                is_default=not existing,
            )
            await self.repo.save(model)
            saved.append(model)
        await cache.delete("aipostway:cache:model_catalog")
        logger.info("models_synced", extra={"event": "sync_models", "provider_id": provider_id, "count": len(saved)})
        return saved

    async def test_provider(self, provider_id: str, principal: Principal) -> dict:
        self._check(principal, "model:configure")
        provider = await self.repo.get_provider(provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        key = await self.pick_key(provider_id)
        started = time.perf_counter()
        await self._fetch_remote_model_items(provider, decrypt_secret(key.encrypted_key))
        return {"ok": True, "key": key.masked_key, "latency_ms": int((time.perf_counter() - started) * 1000)}

    async def create_model(self, body: ModelCreate, principal: Principal) -> ModelCatalog:
        self._check(principal, "model:configure")
        provider = await self.repo.get_provider(body.provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        spec = await self._resolve_for_provider(provider, body.model_name)
        ctx = body.context_length if body.context_length is not None else spec.context_length
        out = body.max_output_tokens if body.max_output_tokens is not None else spec.max_output_tokens
        out = max(128, min(out, ctx))
        model = ModelCatalog(
            provider_id=body.provider_id,
            model_name=body.model_name,
            display_name=body.display_name or body.model_name,
            context_length=ctx,
            max_output_tokens=out,
            context_source=SOURCE_MANUAL if body.context_length is not None else spec.context_source,
            output_source=SOURCE_MANUAL if body.max_output_tokens is not None else (
                SOURCE_DEFAULT if out != spec.max_output_tokens and body.context_length is not None else spec.output_source
            ),
            input_price_per_1k=body.input_price_per_1k,
            output_price_per_1k=body.output_price_per_1k,
        )
        await self.repo.save(model)
        await cache.delete("aipostway:cache:model_catalog")
        return model

    async def update_model(self, model_id: str, body: ModelUpdate, principal: Principal) -> ModelCatalog:
        self._check(principal, "model:configure")
        model = await self.repo.get_model(model_id)
        if not model or model.is_deleted:
            raise NotFoundError("模型不存在")
        data = body.model_dump(exclude_unset=True)
        if "context_length" in data:
            data["context_source"] = SOURCE_MANUAL
            if "max_output_tokens" not in data and data["context_length"] and model.max_output_tokens > data["context_length"]:
                data["max_output_tokens"] = max(128, data["context_length"])
                data["output_source"] = SOURCE_DEFAULT
        if "max_output_tokens" in data:
            data["output_source"] = SOURCE_MANUAL
        if data.get("is_default") is True:
            others = (await self.repo.db.execute(
                select(ModelCatalog).where(
                    ModelCatalog.provider_id == model.provider_id,
                    ModelCatalog.id != model.id,
                    ModelCatalog.is_deleted.is_(False),
                )
            )).scalars().all()
            for other in others:
                other.is_default = False
        if data.get("enabled") is False:
            data["is_default"] = False
        for field, value in data.items():
            setattr(model, field, value)
        await self.repo.db.commit()
        await self.repo.db.refresh(model)
        await cache.delete("aipostway:cache:model_catalog")
        return model

    async def delete_model(self, model_id: str, principal: Principal) -> None:
        self._check(principal, "model:configure")
        model = await self.repo.get_model(model_id)
        if not model or model.is_deleted:
            raise NotFoundError("模型不存在")
        model.is_deleted = True
        model.enabled = False
        model.is_default = False
        agents = (await self.repo.db.execute(
            select(Agent).where(Agent.model_name == model.model_name)
        )).scalars().all()
        for agent in agents:
            agent.model_name = ""
        await self.repo.db.commit()
        await cache.delete("aipostway:cache:model_catalog")

    async def get_model_catalog_cached(self) -> list[ModelCatalog]:
        raw = await cache.get("aipostway:cache:model_catalog")
        if raw:
            import json

            return [ModelCatalog(**m) for m in json.loads(raw)]
        models = await self.repo.get_models()
        import json

        await cache.set(
            "aipostway:cache:model_catalog",
            json.dumps(
                [
                    {
                        "id": m.id, "provider_id": m.provider_id, "model_name": m.model_name,
                        "display_name": m.display_name, "context_length": m.context_length,
                        "max_output_tokens": m.max_output_tokens,
                        "context_source": m.context_source, "output_source": m.output_source,
                        "input_price_per_1k": m.input_price_per_1k,
                        "output_price_per_1k": m.output_price_per_1k,
                        "is_default": m.is_default, "enabled": m.enabled,
                        "created_at": m.created_at, "updated_at": m.updated_at,
                        "created_by": m.created_by, "is_deleted": m.is_deleted,
                    }
                    for m in models
                ],
                default=str,
            ),
            ttl=CACHE_TTL_MODEL_CATALOG,
        )
        return models
