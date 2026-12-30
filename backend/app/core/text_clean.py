"""清洗模型输出中泄漏的训练控制标记，并解析文本形式的工具调用。

部分 OpenAI 兼容模型在长上下文或复杂工具场景下，不会返回标准 tool_calls 字段，
而是把调用写成 <tool_call>NAME<param_key>k</param_key><param_value>v</param_value></tool_call>
这类文本标记；同时可能泄漏 @image#1:xxx、@long-text:、<long_text_quote> 等训练控制符。
本模块把这些标记解析为真实工具调用，或从最终答复/历史轨迹中清除，避免污染报告正文。
"""
from __future__ import annotations

import html
import json
import re
import uuid
from typing import Any

# 训练/多模态控制标记（模型偶尔以纯文本形式泄漏到正文）
_TOKEN_PATTERNS = (
    re.compile(r"@image#\d+:[^\s<>\"'`]+"),
    re.compile(r"@long[-_]?text(?::?\"?>?)?", re.I),
    re.compile(r"</?long[-_]?text(?:_quote)?>", re.I),
    re.compile(r"</?think>", re.I),
    re.compile(r"<\|[a-zA-Z0-9_.-]+\|>"),
    re.compile(r"</?param_(?:key|value)>", re.I),
    re.compile(r"</?tool_call>", re.I),
)
_TOOL_CALL_BLOCK_RE = re.compile(
    r"<tool_call>(.*?)(?:</tool_call>|(?=<tool_call>)|$)", re.S | re.I
)
_PARAM_RE = re.compile(
    r"<param_key>\s*(.*?)\s*</param_key>\s*<param_value>(.*?)</param_value>",
    re.S | re.I,
)
_MARKUP_HINT_RE = re.compile(
    r"<tool_call|<param_key|<param_value|<long_text|@image#\d+:|@long[-_]?text",
    re.I,
)


def sanitize_model_text(text: str | None) -> str | None:
    """移除模型泄漏的控制标记与残缺的工具调用块，保留正常 Markdown 内容。"""
    if not text:
        return text
    cleaned = _TOOL_CALL_BLOCK_RE.sub(" ", text)
    for pattern in _TOKEN_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    # 清除控制标记移除后残留的孤立引号尖括号，例如 '">https://...'
    cleaned = re.sub(r'(?<![\w])"?>\s*(?=https?://)', "", cleaned)
    cleaned = re.sub(r'(https?://[^\s"<>]+)"(?=\s|$)', r"\1", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip() if not text.strip() else cleaned


def has_control_markup(text: str | None) -> bool:
    """判断文本是否仍包含未解析的工具调用或控制标记。"""
    return bool(text and _MARKUP_HINT_RE.search(text))


def _parse_param_value(raw: str) -> Any:
    val = html.unescape(raw).strip()
    if val.startswith("```"):
        val = re.sub(r"^```[a-zA-Z0-9_-]*\s*|\s*```$", "", val, flags=re.S).strip()
    try:
        return json.loads(val)
    except (json.JSONDecodeError, ValueError):
        return val


def _parse_tool_call_body(body: str) -> dict | None:
    body = body.strip()
    if not body:
        return None
    if body.startswith("{"):
        try:
            data = json.loads(body)
            name = data.get("name") or data.get("tool")
            args = data.get("arguments") or data.get("params") or {}
            if isinstance(args, str):
                args = json.loads(args)
            if name:
                return {
                    "id": data.get("id") or uuid.uuid4().hex[:12],
                    "name": str(name),
                    "arguments": args if isinstance(args, dict) else {},
                }
        except (json.JSONDecodeError, ValueError, AttributeError):
            pass
    match = re.match(r"([A-Za-z0-9_.-]+)\s*(.*)", body, re.S)
    if not match:
        return None
    name, rest = match.group(1), match.group(2)
    arguments: dict[str, Any] = {}
    for raw_key, raw_value in _PARAM_RE.findall(rest):
        key = html.unescape(raw_key).strip()
        if key:
            arguments[key] = _parse_param_value(raw_value)
    return {"id": uuid.uuid4().hex[:12], "name": name, "arguments": arguments}


def extract_text_tool_calls(
    content: str | None, allowed_names: set[str]
) -> tuple[str, list[dict]]:
    """从模型文本中解析工具调用，返回 (清洗后的正文, tool_calls)。"""
    if not content or "<tool_call" not in content.lower():
        return sanitize_model_text(content) or "", []
    calls: list[dict] = []
    spans: list[tuple[int, int]] = []
    for match in _TOOL_CALL_BLOCK_RE.finditer(content):
        spans.append((match.start(), match.end()))
        call = _parse_tool_call_body(match.group(1))
        if call and call["name"] in allowed_names:
            calls.append(call)
    cleaned = content
    for start, end in reversed(spans):
        cleaned = cleaned[:start] + cleaned[end:]
    return sanitize_model_text(cleaned) or "", calls
