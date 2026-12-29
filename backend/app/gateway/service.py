from __future__ import annotations

import json
import time
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone

import httpx

from app.core.config import get_settings
from app.core.errors import (
    ForbiddenError, ModelKeyInvalidError, NotFoundError, RateLimitError,
    ServiceUnavailableError, UpstreamError,
)
from app.core.logging import get_logger, request_id_var
from app.core.redis import cache
from app.core.security import decrypt_secret
from app.gateway.repository import GatewayRepository
from app.models import GatewayCallLog
from app.models_config.repository import ModelsRepository
from app.models_config.service import ModelsService
from app.shared.deps import Principal

logger = get_logger("aipostway.gateway")


def estimate_tokens(messages: list[dict]) -> int:
    return max(1, sum(len(json.dumps(m, ensure_ascii=False, default=str)) for m in messages) // 3)


class GatewayService:
    """所有模型调用的唯一出口：鉴权限流 → 选 Key → 上游调用 → Token 计量 → 审计。"""

    def __init__(self, repo: GatewayRepository, models_repo: ModelsRepository) -> None:
        self.repo = repo
        self.models_service = ModelsService(models_repo)

    async def _check_limits(self, principal: Principal, app_id: str | None) -> None:
        s = get_settings()
        ok, _ = await cache.sliding_window(f"aipostway:rpm:org:{principal.org_id}", 5000, 60)
        if not ok:
            raise RateLimitError("组织请求频率超限")
        ok, _ = await cache.sliding_window(
            f"aipostway:rpm:app:{app_id or principal.org_id}", s.rate_limit_rpm, 60
        )
        if not ok:
            raise RateLimitError("应用请求频率超限")

    async def _prepare(self, model_name: str, principal: Principal):
        catalog = await self.models_service.get_model_catalog_cached()
        model = next((m for m in catalog if m.model_name == model_name), None)
        if not model:
            raise NotFoundError(f"模型 {model_name} 不存在或未启用")
        repo = self.models_service.repo
        provider = await repo.get_provider(model.provider_id)
        if not provider or provider.status != "active":
            raise ServiceUnavailableError("模型所属厂商不可用")
        return model, provider

    async def _call_upstream(
        self, provider, api_key: str, body: dict
    ) -> tuple[dict, str]:
        """返回 (响应 JSON, 错误码)，错误码为空表示成功。"""
        if provider.protocol == "mock":
            user_text = " ".join(
                str(m.get("content", "")) for m in body["messages"] if m.get("role") == "user"
            )
            reply = (
                f"【AIPostway 演示模型】已收到问题：「{user_text[:120]}」。\n"
                "建议从以下维度展开分析：1) 明确目标与指标口径；2) 校验数据源与异常波动；"
                "3) 给出可执行改进建议与优先级。当前使用本地演示模型，配置真实厂商密钥后即可切换至生产模型。"
            )
            prompt_tokens = estimate_tokens(body["messages"])
            completion_tokens = max(1, len(reply) // 3)
            return (
                {
                    "id": "chatcmpl-" + uuid.uuid4().hex[:12],
                    "object": "chat.completion",
                    "model": body["model"],
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}],
                    "usage": {
                        "prompt_tokens": prompt_tokens,
                        "completion_tokens": completion_tokens,
                        "total_tokens": prompt_tokens + completion_tokens,
                    },
                },
                "",
            )

        url = provider.base_url.rstrip("/") + (
            "/v1/messages" if provider.protocol == "anthropic" else "/chat/completions"
        )
        headers = {"Content-Type": "application/json"}
        payload = dict(body)
        if provider.protocol == "anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
            system = "\n".join(str(m["content"]) for m in body["messages"] if m.get("role") == "system")
            payload = {
                "model": body["model"],
                "max_tokens": body.get("max_tokens", 2048),
                "messages": [m for m in body["messages"] if m.get("role") != "system"],
            }
            if system:
                payload["system"] = system
        else:
            headers["Authorization"] = f"Bearer {api_key}"

        try:
            async with httpx.AsyncClient(timeout=get_settings().upstream_timeout_seconds) as client:
                resp = await client.post(url, headers=headers, json=payload)
        except httpx.TimeoutException:
            return {}, "TIMEOUT"
        except httpx.HTTPError:
            return {}, "UPSTREAM_ERROR"
        if resp.status_code in (401, 403):
            return {}, "MODEL_KEY_INVALID"
        if resp.status_code == 429:
            return {}, "429"
        if resp.status_code >= 500:
            return {}, str(resp.status_code)
        if resp.status_code >= 400:
            return {}, f"HTTP_{resp.status_code}"
        data = resp.json()
        if provider.protocol == "anthropic":
            text = "".join(b.get("text", "") for b in data.get("content", []) if isinstance(b, dict))
            usage = data.get("usage", {})
            pt = usage.get("input_tokens", estimate_tokens(body["messages"]))
            ct = usage.get("output_tokens", max(1, len(text) // 3))
            data = {
                "id": data.get("id", ""),
                "object": "chat.completion",
                "model": body["model"],
                "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": pt + ct},
            }
        return data, ""

    async def chat(self, body, principal: Principal) -> dict:
        if not principal.has("gateway:call"):
            raise ForbiddenError()
        await self._check_limits(principal, body.app_id)
        rid = request_id_var.get()
        model, provider = await self._prepare(body.model, principal)
        payload = {
            "model": model.model_name,
            "messages": body.messages,
            "temperature": body.temperature,
            "max_tokens": body.max_tokens,
        }
        payload = {k: v for k, v in payload.items() if v is not None}

        started = time.perf_counter()
        attempts = 0
        last_error = ""
        while attempts < 3:
            attempts += 1
            try:
                key = await self.models_service.pick_key(provider.id)
            except ServiceUnavailableError as exc:
                await self._write_log(rid, principal, body, model, 0, 0, 0, 0, int((time.perf_counter() - started) * 1000), "failed", "NO_AVAILABLE_KEY", False)
                raise exc
            api_key = "" if provider.protocol == "mock" else decrypt_secret(key.encrypted_key)
            resp, err = await self._call_upstream(provider, api_key, payload)
            if not err:
                await self.repo.mark_key_result(key.id, True)
                usage = resp.get("usage", {})
                pt = int(usage.get("prompt_tokens", estimate_tokens(body.messages)))
                ct = int(usage.get("completion_tokens", 0))
                total = pt + ct
                cost = round(pt / 1000 * model.input_price_per_1k + ct / 1000 * model.output_price_per_1k, 6)
                latency = int((time.perf_counter() - started) * 1000)
                await self._write_log(rid, principal, body, model, pt, ct, total, cost, latency, "success", None, False)
                return {
                    **resp,
                    "aipostway": {
                        "request_id": rid,
                        "model": model.model_name,
                        "provider": provider.name,
                        "cost_cny": cost,
                        "latency_ms": latency,
                    },
                }
            last_error = err
            await self.repo.mark_key_result(key.id, False, err)
            logger.warning("upstream_key_failed", extra={"event": "key_fail", "provider_id": provider.id, "error_code": err})
            if err == "MODEL_KEY_INVALID" and attempts >= 2:
                break

        latency = int((time.perf_counter() - started) * 1000)
        await self._write_log(rid, principal, body, model, 0, 0, 0, 0, latency, "failed", last_error, False)
        if last_error == "MODEL_KEY_INVALID":
            raise ModelKeyInvalidError()
        raise UpstreamError(f"上游模型调用失败（{last_error}）", code=last_error)

    async def stream_chat(self, body, principal: Principal) -> AsyncIterator[str]:
        """流式 SSE 透传与计量。"""
        if not principal.has("gateway:call"):
            raise ForbiddenError()
        await self._check_limits(principal, body.app_id)
        rid = request_id_var.get()
        model, provider = await self._prepare(body.model, principal)
        started = time.perf_counter()
        key = await self.models_service.pick_key(provider.id)
        api_key = "" if provider.protocol == "mock" else decrypt_secret(key.encrypted_key)
        payload = {
            "model": model.model_name,
            "messages": body.messages,
            "stream": True,
            "temperature": body.temperature,
            "max_tokens": body.max_tokens,
        }
        payload = {k: v for k, v in payload.items() if v is not None}

        if provider.protocol == "mock":
            full_text = (
                "【流式演示】已接收您的请求。AIPostway 会按照规划、工具调用、反思与报告生成"
                "四个阶段处理任务，并将全过程记录到审计日志。"
            )
            pt = estimate_tokens(body.messages)
            for idx, chunk in enumerate(full_text):
                delta = {"choices": [{"delta": {"content": chunk}, "index": 0}]}
                yield f"data: {json.dumps(delta, ensure_ascii=False)}\n\n"
            ct = max(1, len(full_text) // 3)
            cost = round(pt / 1000 * model.input_price_per_1k + ct / 1000 * model.output_price_per_1k, 6)
            await self.repo.mark_key_result(key.id, True)
            await self._write_log(rid, principal, body, model, pt, ct, pt + ct, cost, int((time.perf_counter() - started) * 1000), "success", None, True)
            yield "data: [DONE]\n\n"
            return

        url = provider.base_url.rstrip("/") + "/chat/completions"
        collected = ""
        async with httpx.AsyncClient(timeout=get_settings().upstream_timeout_seconds) as client:
            try:
                async with client.stream("POST", url, headers={"Authorization": f"Bearer {api_key}"}, json=payload) as resp:
                    if resp.status_code >= 400:
                        err = "MODEL_KEY_INVALID" if resp.status_code in (401, 403) else str(resp.status_code)
                        await self.repo.mark_key_result(key.id, False, err)
                        await self._write_log(rid, principal, body, model, 0, 0, 0, 0, int((time.perf_counter() - started) * 1000), "failed", err, True)
                        raise UpstreamError("上游流式调用失败", code=err)
                    async for line in resp.aiter_lines():
                        if line.startswith("data: "):
                            data_str = line[6:]
                            if data_str.strip() == "[DONE]":
                                break
                            try:
                                chunk = json.loads(data_str)
                                delta = chunk.get("choices", [{}])[0].get("delta", {}).get("content", "")
                                collected += delta
                            except Exception:
                                pass
                            yield line + "\n\n"
            except httpx.HTTPError as exc:
                await self.repo.mark_key_result(key.id, False, "UPSTREAM_ERROR")
                await self._write_log(rid, principal, body, model, 0, 0, 0, 0, int((time.perf_counter() - started) * 1000), "failed", "UPSTREAM_ERROR", True)
                raise UpstreamError("上游连接中断") from exc
        pt = estimate_tokens(body.messages)
        ct = max(1, len(collected) // 3)
        cost = round(pt / 1000 * model.input_price_per_1k + ct / 1000 * model.output_price_per_1k, 6)
        await self.repo.mark_key_result(key.id, True)
        await self._write_log(rid, principal, body, model, pt, ct, pt + ct, cost, int((time.perf_counter() - started) * 1000), "success", None, True)
        yield "data: [DONE]\n\n"

    async def _write_log(
        self, rid, principal, body, model, pt, ct, total, cost, latency, status, error_code, streaming
    ) -> None:
        log = GatewayCallLog(
            request_id=rid,
            org_id=principal.org_id,
            app_id=body.app_id,
            user_id=principal.user_id,
            provider_id=model.provider_id,
            model_id=model.id,
            model_name=model.model_name,
            prompt_tokens=pt,
            completion_tokens=ct,
            total_tokens=total,
            cost_cny=cost,
            latency_ms=latency,
            status=status,
            error_code=error_code,
            streaming=streaming,
            created_at=datetime.now(timezone.utc),
        )
        try:
            await self.repo.save_log(log)
        except Exception:
            logger.exception("failed_to_write_call_log")
