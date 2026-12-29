from __future__ import annotations

import json
import re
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

    # ----------------------------------------------------------------------- #
    # Function Calling：模型自主选择工具，后端执行真实工具后回灌结果继续推理
    # ----------------------------------------------------------------------- #
    @staticmethod
    def _to_anthropic_messages(messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts: list[str] = []
        converted: list[dict] = []
        for m in messages:
            role = m.get("role")
            if role == "system":
                system_parts.append(str(m.get("content", "")))
                continue
            if role == "assistant" and m.get("tool_calls"):
                blocks: list[dict] = []
                if m.get("content"):
                    blocks.append({"type": "text", "text": str(m["content"])})
                for call in m["tool_calls"]:
                    fn = call.get("function", {})
                    try:
                        inp = fn.get("arguments") or {}
                        if isinstance(inp, str):
                            inp = json.loads(inp)
                    except json.JSONDecodeError:
                        inp = {}
                    blocks.append({"type": "tool_use", "id": call.get("id", ""), "name": fn.get("name", ""), "input": inp})
                converted.append({"role": "assistant", "content": blocks})
            elif role == "tool":
                converted.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": m.get("tool_call_id", ""),
                        "content": str(m.get("content", "")),
                    }],
                })
            else:
                converted.append({"role": role or "user", "content": m.get("content", "")})
        return "\n".join(system_parts), converted

    @staticmethod
    def _normalize_tool_calls(raw: list[dict] | None, protocol: str) -> list[dict]:
        calls: list[dict] = []
        for item in raw or []:
            if not isinstance(item, dict):
                continue
            if protocol == "anthropic" and item.get("type") == "tool_use":
                args = item.get("input") or {}
                calls.append({
                    "id": item.get("id") or uuid.uuid4().hex[:12],
                    "name": str(item.get("name", "")),
                    "arguments": args if isinstance(args, dict) else {},
                })
                continue
            fn = item.get("function") or {}
            name = fn.get("name") or item.get("name")
            if not name:
                continue
            args = fn.get("arguments") or item.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            calls.append({
                "id": item.get("id") or uuid.uuid4().hex[:12],
                "name": str(name),
                "arguments": args if isinstance(args, dict) else {},
            })
        return calls

    def _mock_tool_decision(self, body, tools: list[dict]) -> dict:
        """演示模型：工具选择规则确定，但工具执行与结果完全真实。

        配置任意真实厂商 API Key 后，本分支不再触发，改由真实模型自主 Function Calling。
        """
        names = {t["function"]["name"] for t in tools}
        messages = body.messages
        user_text = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
        tool_msgs = [m for m in messages if m.get("role") == "tool"]
        last_tool = tool_msgs[-1] if tool_msgs else None
        pt = estimate_tokens(messages)

        def make_call(name: str, args: dict) -> dict:
            call = {
                "id": "call_" + uuid.uuid4().hex[:10],
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
            }
            return {
                "content": "",
                "tool_calls": [call],
                "usage": {"prompt_tokens": pt, "completion_tokens": 24, "total_tokens": pt + 24},
            }

        # 第 2+ 轮：基于上一轮真实工具结果继续编排
        if last_tool:
            last_name = str(last_tool.get("name", ""))
            last_content = str(last_tool.get("content", ""))
            if last_name == "list_files":
                try:
                    entries = json.loads(last_content).get("entries", [])
                    data_files = [
                        e["path"] for e in entries
                        if e.get("type") == "file"
                        and not str(e["path"]).startswith("reports/")
                        and str(e["path"]).lower().endswith((".csv", ".json", ".txt", ".md", ".log"))
                    ]
                    first_file = next((p for p in data_files if any(k in user_text for k in p.lower())), None)
                    first_file = first_file or (data_files[0] if data_files else None)
                    if first_file and "read_file" in names:
                        return make_call("read_file", {"path": first_file})
                    first_dir = next(
                        (e["path"] for e in entries if e.get("type") == "dir" and e["path"] != "reports"),
                        None,
                    )
                    if first_dir and "list_files" in names:
                        return make_call("list_files", {"path": first_dir})
                except (json.JSONDecodeError, AttributeError):
                    pass
            if last_name == "read_file" and "analyze_text" in names:
                match = re.search(r"文件：([^\n]+)\n([\s\S]*)", last_content)
                if match:
                    return make_call("analyze_text", {
                        "text": match.group(2)[:12000],
                        "format": "auto",
                        "title": match.group(1),
                    })
            chain = " → ".join(str(m.get("name", "")) for m in tool_msgs)
            key_result = str(last_tool.get("content", ""))[:1800]
            summary = (
                "【本地演示模型 · 工具真实执行】\n\n"
                f"工具调用链：{chain}\n\n"
                "### 关键发现（来自真实工具输出）\n\n"
                f"{key_result}\n\n"
                "> 当前为本地演示模型，仅按确定性规则编排工具；在「模型配置」接入真实厂商 API Key 后，"
                "将由模型自主决定工具调用与推理总结。"
            )
            return {
                "content": summary,
                "tool_calls": [],
                "usage": {"prompt_tokens": pt, "completion_tokens": len(summary) // 3, "total_tokens": pt + len(summary) // 3},
            }

        # 第 1 轮：根据目标选择真实工具
        url_match = re.search(r"https?://[^\s，。、\"']+", user_text)
        if url_match and "http_get" in names:
            return make_call("http_get", {"url": url_match.group(0)})
        expr_match = re.search(r"[\d.]+\s*(?:\+|\-|\*|/|×|÷)\s*[\d.]+(?:\s*(?:\+|\-|\*|/|×|÷)\s*[\d.]+)*", user_text)
        if expr_match and "calculator" in names:
            return make_call("calculator", {"expression": expr_match.group(0).replace("×", "*").replace("÷", "/")})
        if any(k in user_text for k in ("知识库", "制度", "规范", "文档检索")) and "search_knowledge" in names:
            return make_call("search_knowledge", {"query": user_text[:120]})
        if "list_files" in names:
            return make_call("list_files", {"path": ""})
        if "calculator" in names:
            return make_call("calculator", {"expression": "1+1"})
        return {"content": "当前 Agent 未启用任何工具。", "tool_calls": [], "usage": {}}

    async def chat_with_tools(
        self, body, principal: Principal, tools: list[dict]
    ) -> dict:
        """带工具定义调用模型；返回 {content, tool_calls, usage, aipostway}。"""
        if not principal.has("gateway:call"):
            raise ForbiddenError()
        await self._check_limits(principal, body.app_id)
        rid = request_id_var.get()
        model, provider = await self._prepare(body.model, principal)
        started = time.perf_counter()

        if provider.protocol == "mock":
            result = self._mock_tool_decision(body, tools)
            result["tool_calls"] = self._normalize_tool_calls(result.get("tool_calls"), "openai")
            usage = result.get("usage", {})
            pt = int(usage.get("prompt_tokens", estimate_tokens(body.messages)))
            ct = int(usage.get("completion_tokens", 0))
            cost = round(pt / 1000 * model.input_price_per_1k + ct / 1000 * model.output_price_per_1k, 6)
            latency = int((time.perf_counter() - started) * 1000)
            await self._write_log(rid, principal, body, model, pt, ct, pt + ct, cost, latency, "success", None, False)
            return {
                **result,
                "aipostway": {"request_id": rid, "model": model.model_name,
                              "provider": provider.name, "cost_cny": cost, "latency_ms": latency,
                              "demo_mode": True},
            }

        if provider.protocol == "anthropic":
            system, anthropic_messages = self._to_anthropic_messages(body.messages)
            payload = {
                "model": model.model_name,
                "max_tokens": body.max_tokens or 2048,
                "messages": anthropic_messages,
                "tools": [
                    {"name": t["function"]["name"], "description": t["function"].get("description", ""),
                     "input_schema": t["function"].get("parameters", {"type": "object", "properties": {}})}
                    for t in tools
                ],
            }
            if system:
                payload["system"] = system
            url = provider.base_url.rstrip("/") + "/v1/messages"
            headers = {"Content-Type": "application/json", "x-api-key": "", "anthropic-version": "2023-06-01"}
        else:
            payload = {
                "model": model.model_name,
                "messages": body.messages,
                "tools": tools,
                "tool_choice": "auto",
                "temperature": body.temperature,
                "max_tokens": body.max_tokens,
            }
            payload = {k: v for k, v in payload.items() if v is not None}
            url = provider.base_url.rstrip("/") + "/chat/completions"
            headers = {"Content-Type": "application/json", "Authorization": "Bearer "}

        attempts = 0
        last_error = ""
        while attempts < 3:
            attempts += 1
            try:
                key = await self.models_service.pick_key(provider.id)
            except ServiceUnavailableError as exc:
                await self._write_log(rid, principal, body, model, 0, 0, 0, 0, int((time.perf_counter() - started) * 1000), "failed", "NO_AVAILABLE_KEY", False)
                raise exc
            api_key = decrypt_secret(key.encrypted_key)
            req_headers = dict(headers)
            if provider.protocol == "anthropic":
                req_headers["x-api-key"] = api_key
            else:
                req_headers["Authorization"] += api_key
            try:
                async with httpx.AsyncClient(timeout=get_settings().upstream_timeout_seconds) as client:
                    resp = await client.post(url, headers=req_headers, json=payload)
            except httpx.HTTPError:
                resp = None
                last_error = "UPSTREAM_ERROR"

            if resp is not None:
                if resp.status_code in (401, 403):
                    last_error = "MODEL_KEY_INVALID"
                elif resp.status_code == 429:
                    last_error = "429"
                elif resp.status_code >= 500:
                    last_error = str(resp.status_code)
                elif resp.status_code >= 400:
                    last_error = f"HTTP_{resp.status_code}"
                else:
                    data = resp.json()
                    if provider.protocol == "anthropic":
                        content = "".join(b.get("text", "") for b in data.get("content", []) if isinstance(b, dict) and b.get("type") == "text")
                        raw_calls = [b for b in data.get("content", []) if isinstance(b, dict) and b.get("type") == "tool_use"]
                        usage = data.get("usage", {})
                        pt = int(usage.get("input_tokens", estimate_tokens(body.messages)))
                        ct = int(usage.get("output_tokens", 0))
                    else:
                        msg = data.get("choices", [{}])[0].get("message", {})
                        content = msg.get("content") or ""
                        raw_calls = msg.get("tool_calls")
                        usage = data.get("usage", {})
                        pt = int(usage.get("prompt_tokens", estimate_tokens(body.messages)))
                        ct = int(usage.get("completion_tokens", 0))
                    total = pt + ct
                    cost = round(pt / 1000 * model.input_price_per_1k + ct / 1000 * model.output_price_per_1k, 6)
                    latency = int((time.perf_counter() - started) * 1000)
                    await self.repo.mark_key_result(key.id, True)
                    await self._write_log(rid, principal, body, model, pt, ct, total, cost, latency, "success", None, False)
                    return {
                        "content": content,
                        "tool_calls": self._normalize_tool_calls(raw_calls, provider.protocol),
                        "usage": {"prompt_tokens": pt, "completion_tokens": ct, "total_tokens": total},
                        "aipostway": {"request_id": rid, "model": model.model_name,
                                      "provider": provider.name, "cost_cny": cost, "latency_ms": latency},
                    }
            await self.repo.mark_key_result(key.id, False, last_error)
            if last_error == "MODEL_KEY_INVALID" and attempts >= 2:
                break

        latency = int((time.perf_counter() - started) * 1000)
        await self._write_log(rid, principal, body, model, 0, 0, 0, 0, latency, "failed", last_error, False)
        if last_error == "MODEL_KEY_INVALID":
            raise ModelKeyInvalidError()
        raise UpstreamError(f"上游模型调用失败（{last_error}）", code=last_error)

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
