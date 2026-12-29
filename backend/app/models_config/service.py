from __future__ import annotations

import ipaddress
import time
import uuid
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ServiceUnavailableError, UpstreamError
from app.core.logging import get_logger
from app.core.redis import CACHE_TTL_KEY_STATE, CACHE_TTL_MODEL_CATALOG, cache
from app.core.security import decrypt_secret, encrypt_secret, mask_secret
from app.models import Agent, ModelCatalog, Provider, ProviderKey
from app.models_config.repository import ModelsRepository
from app.models_config.schemas import ModelCreate, ModelUpdate, ProviderCreate, ProviderKeyCreate
from app.shared.deps import Principal

logger = get_logger("aipostway.models")


def validate_endpoint(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ConflictError("厂商 Base URL 必须是合法的 http/https 地址")
    if get_settings().env == "production":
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
            raise ServiceUnavailableError("该厂商暂无可用 API Key，请检查密钥状态或配额")
        cursor = int(cached or "0")
        weighted: list[ProviderKey] = []
        for k in keys:
            weighted.extend([k] * k.weight)
        chosen = weighted[cursor % len(weighted)]
        await cache.set(cache_key, str(cursor + 1), ttl=CACHE_TTL_KEY_STATE)
        return chosen

    async def _fetch_remote_models(self, provider: Provider, api_key: str) -> list[str]:
        headers = (
            {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
            if provider.protocol == "anthropic"
            else {"Authorization": f"Bearer {api_key}"}
        )
        url = provider.base_url.rstrip("/") + "/models"
        timeout = get_settings().upstream_timeout_seconds
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code in (401, 403):
            raise UpstreamError("厂商密钥鉴权失败，请检查 API Key", code="MODEL_KEY_INVALID")
        if resp.status_code >= 400:
            raise UpstreamError(f"拉取模型列表失败（上游返回 {resp.status_code}）")
        data = resp.json()
        items = data.get("data", data.get("models", []))
        return [m["id"] if isinstance(m, dict) else str(m) for m in items]

    async def sync_models(self, provider_id: str, principal: Principal) -> list[ModelCatalog]:
        self._check(principal, "model:configure")
        provider = await self.repo.get_provider(provider_id)
        if not provider:
            raise NotFoundError("厂商不存在")
        key = await self.pick_key(provider_id)
        names = await self._fetch_remote_models(provider, decrypt_secret(key.encrypted_key))
        existing = {m.model_name: m for m in await self.repo.get_models(provider_id)}
        saved = []
        for name in names:
            if name in existing:
                saved.append(existing[name])
                continue
            model = ModelCatalog(
                provider_id=provider_id,
                model_name=name,
                display_name=name,
                context_length=int(provider.config_json.get("context_length", 8192)),
                max_output_tokens=int(provider.config_json.get("max_output_tokens", 8192)),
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
        await self._fetch_remote_models(provider, decrypt_secret(key.encrypted_key))
        return {"ok": True, "key": key.masked_key, "latency_ms": int((time.perf_counter() - started) * 1000)}

    async def create_model(self, body: ModelCreate, principal: Principal) -> ModelCatalog:
        self._check(principal, "model:configure")
        if not await self.repo.get_provider(body.provider_id):
            raise NotFoundError("厂商不存在")
        model = ModelCatalog(
            provider_id=body.provider_id,
            model_name=body.model_name,
            display_name=body.display_name or body.model_name,
            context_length=body.context_length,
            max_output_tokens=body.max_output_tokens,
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
