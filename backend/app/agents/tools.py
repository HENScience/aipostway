"""Agent 真实工具执行层。

所有工具均为可执行实现（不是提示词占位）：模型通过 Function Calling 选择工具与参数，
后端真实执行计算、HTTP 请求、文件/表格分析、报告落盘、MCP tools/call 与知识库检索，
并将真实输出回灌给模型继续推理。
"""
from __future__ import annotations

import ast
import csv
import io
import ipaddress
import json
import math
import operator
import re
import socket
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.models import AgentKnowledge, KbChunk, McpServer, Skill

logger = get_logger("aipostway.agents.tools")

MAX_TEXT_CHARS = 12000
MAX_HTTP_BYTES = 200_000
MAX_FILE_BYTES = 200_000
BUILTIN_TOOL_NAMES = (
    "calculator",
    "http_get",
    "analyze_text",
    "list_files",
    "read_file",
    "save_report",
    "search_knowledge",
    "search_agent_knowledge",
    "get_skill_spec",
)


# --------------------------------------------------------------------------- #
# 安全计算
# --------------------------------------------------------------------------- #
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS = {
    "abs": abs, "round": round, "min": min, "max": max, "sum": sum,
    "pow": pow, "sqrt": math.sqrt, "log": math.log, "log10": math.log10,
    "exp": math.exp, "floor": math.floor, "ceil": math.ceil,
    "sin": math.sin, "cos": math.cos, "tan": math.tan,
}


def _eval_node(node: ast.AST) -> Any:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("指数过大，拒绝计算")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        if node.keywords:
            raise ValueError("不支持关键字参数")
        return _FUNCS[node.func.id](*[_eval_node(a) for a in node.args])
    if isinstance(node, ast.List):
        return [_eval_node(e) for e in node.elts]
    raise ValueError("表达式包含不允许的语法")


def tool_calculator(expression: str) -> str:
    expr = str(expression).strip()
    if not expr or len(expr) > 400:
        raise ValueError("表达式为空或过长")
    tree = ast.parse(expr, mode="eval")
    value = _eval_node(tree.body)
    if isinstance(value, float):
        value = round(value, 10)
    return f"表达式：{expr}\n计算结果：{value}"


# --------------------------------------------------------------------------- #
# HTTP 读取（含 SSRF 防护）
# --------------------------------------------------------------------------- #
def _assert_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("仅允许 http/https 协议的公网地址")
    host = parsed.hostname.lower()
    if host in ("localhost", "metadata.google.internal") or host.endswith((".local", ".internal")):
        raise ValueError("禁止访问内网或本机地址")
    candidates: list[str] = []
    try:
        candidates.append(str(ipaddress.ip_address(host)))
    except ValueError:
        try:
            for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM):
                candidates.append(info[4][0])
        except socket.gaierror as exc:
            raise ValueError(f"域名解析失败：{host}") from exc
    for addr in candidates:
        ip = ipaddress.ip_address(addr)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("目标地址属于私有/保留网段，已拒绝访问")
    return url


async def tool_http_get(url: str) -> str:
    safe_url = _assert_public_url(str(url))
    async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
        async with client.stream("GET", safe_url, headers={"User-Agent": "AIPostway-Agent/1.0"}) as resp:
            chunks: list[bytes] = []
            size = 0
            async for chunk in resp.aiter_bytes():
                size += len(chunk)
                if size > MAX_HTTP_BYTES:
                    break
                chunks.append(chunk)
            content_type = resp.headers.get("content-type", "")
            status = resp.status_code
            final_url = str(resp.url)
    _assert_public_url(final_url)
    text = b"".join(chunks).decode("utf-8", errors="replace")
    text = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return f"URL：{final_url}\nHTTP 状态：{status}\nContent-Type：{content_type}\n正文摘录：\n{text[:MAX_TEXT_CHARS]}"


# --------------------------------------------------------------------------- #
# 文本 / CSV / JSON 真实统计分析
# --------------------------------------------------------------------------- #
def _summarize_numbers(values: list[float]) -> dict:
    if not values:
        return {}
    ordered = sorted(values)
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    std = math.sqrt(variance)
    outliers = [v for v in values if std > 0 and abs(v - mean) > 3 * std]
    return {
        "count": len(values),
        "sum": round(sum(values), 4),
        "mean": round(mean, 4),
        "min": round(ordered[0], 4),
        "max": round(ordered[-1], 4),
        "std": round(std, 4),
        "outliers_3sigma": len(outliers),
    }


def _to_float(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", "").replace("¥", "").replace("%", "")
    try:
        return float(text)
    except ValueError:
        return None


def tool_analyze_text(text: str, format: str = "auto", title: str = "") -> str:
    raw = str(text)
    if len(raw) > MAX_FILE_BYTES:
        raw = raw[:MAX_FILE_BYTES]
    fmt = (format or "auto").lower()
    header = f"分析对象：{title or '(内联数据)'}\n"

    if fmt in ("auto", "json"):
        stripped = raw.lstrip()
        if stripped.startswith(("{", "[")):
            try:
                data = json.loads(stripped)
            except json.JSONDecodeError as exc:
                if fmt == "json":
                    raise ValueError(f"JSON 解析失败：{exc}") from exc
                data = None
            if data is not None:
                rows = data if isinstance(data, list) else [data]
                numeric: dict[str, list[float]] = {}
                keys: Counter = Counter()
                for row in rows:
                    if isinstance(row, dict):
                        for k, v in row.items():
                            keys[str(k)] += 1
                            num = _to_float(v)
                            if num is not None:
                                numeric[str(k)].append(num)
                lines = [header, f"格式：JSON（记录数 {len(rows)}）", f"字段：{dict(keys)}"]
                for k, vals in numeric.items():
                    lines.append(f"数值字段 {k}：{json.dumps(_summarize_numbers(vals), ensure_ascii=False)}")
                lines.append("样本：" + json.dumps(rows[:3], ensure_ascii=False, default=str)[:1500])
                return "\n".join(lines)

    if fmt in ("auto", "csv"):
        sample = raw[:4000]
        if "," in sample or "\t" in sample or fmt == "csv":
            try:
                dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
                reader = csv.DictReader(io.StringIO(raw), dialect=dialect)
                rows = list(reader)
            except (csv.Error, UnicodeDecodeError) as exc:
                if fmt == "csv":
                    raise ValueError(f"CSV 解析失败：{exc}") from exc
                rows = []
            if rows:
                fields = [f for f in (reader.fieldnames or []) if f]
                numeric = {}
                for field in fields:
                    vals = [n for n in (_to_float(r.get(field)) for r in rows) if n is not None]
                    if len(vals) >= max(1, len(rows) // 2):
                        numeric[field] = vals
                lines = [header, f"格式：CSV（{len(rows)} 行 × {len(fields)} 列）", f"列名：{fields}"]
                for field, vals in numeric.items():
                    lines.append(f"数值列 {field}：{json.dumps(_summarize_numbers(vals), ensure_ascii=False)}")
                lines.append("前 5 行：" + json.dumps(rows[:5], ensure_ascii=False, default=str)[:1500])
                return "\n".join(lines)

    lines_list = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    words = re.findall(r"[A-Za-z0-9_]{2,}|[\u4e00-\u9fff]{2,8}", raw)
    nums = [n for n in (_to_float(w) for w in re.findall(r"-?\d+(?:\.\d+)?", raw)) if n is not None]
    top = Counter(words).most_common(12)
    result = [
        header,
        f"格式：纯文本（{len(lines_list)} 行，{len(raw)} 字符）",
        f"高频词：{top}",
        f"数值分布：{json.dumps(_summarize_numbers(nums), ensure_ascii=False)}",
        "文本摘录：" + " ".join(lines_list)[:2000],
    ]
    return "\n".join(result)


# --------------------------------------------------------------------------- #
# 工作区文件读写
# --------------------------------------------------------------------------- #
def _safe_path(rel: str) -> Path:
    base = Path(get_settings().storage_dir).resolve()
    target = (base / str(rel or "")).resolve()
    if not target.is_relative_to(base):
        raise ValueError("禁止访问工作区目录之外的文件")
    return target


def tool_list_files(path: str = "") -> str:
    base = _safe_path(path)
    if not base.exists():
        return f"目录不存在：{path or '.'}"
    if base.is_file():
        return f"文件：{path}（{base.stat().st_size} 字节）"
    entries = []
    for item in sorted(base.iterdir(), key=lambda p: (p.is_dir(), p.name))[:100]:
        if item.name.startswith("."):
            continue
        rel = str(item.relative_to(Path(get_settings().storage_dir).resolve()))
        entries.append({
            "path": rel,
            "type": "dir" if item.is_dir() else "file",
            "size": item.stat().st_size if item.is_file() else 0,
            "mtime": datetime.fromtimestamp(item.stat().st_mtime, tz=timezone.utc).isoformat(),
        })
    return json.dumps({"path": path or ".", "count": len(entries), "entries": entries}, ensure_ascii=False, indent=2)


def tool_read_file(path: str) -> str:
    target = _safe_path(path)
    if not target.is_file():
        raise ValueError(f"文件不存在：{path}")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"文件超过 {MAX_FILE_BYTES // 1024}KB 限制，请缩小范围后重试")
    content = target.read_text(encoding="utf-8", errors="replace")
    return f"文件：{path}（{target.stat().st_size} 字节）\n{content[:MAX_TEXT_CHARS]}"


def tool_save_report(title: str, content: str) -> str:
    title = str(title or "Agent 分析报告").strip()[:120]
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", title).strip("_") or "report"
    folder = _safe_path("reports")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = folder / f"{stamp}_{slug}.md"
    body = f"# {title}\n\n{content}"
    target.write_text(body, encoding="utf-8")
    return json.dumps(
        {"saved": True, "path": str(target.relative_to(Path(get_settings().storage_dir).resolve())),
         "bytes": len(body.encode("utf-8"))},
        ensure_ascii=False,
    )


# --------------------------------------------------------------------------- #
# 知识库 / Skill / MCP 真实查询与调用
# --------------------------------------------------------------------------- #
async def tool_search_knowledge(db: AsyncSession, query: str, limit: int = 5, agent_id: str | None = None) -> str:
    q = str(query or "").strip()
    if not q:
        raise ValueError("检索关键词不能为空")
    terms = [t for t in re.split(r"\s+|[,，、]+", q) if t][:8]
    rows = (await db.execute(select(KbChunk).limit(500))).scalars().all()
    hits = []
    for chunk in rows:
        haystack = f"{chunk.content} {' '.join(chunk.keywords or [])}".lower()
        score = sum(1 for t in terms if t.lower() in haystack)
        if score:
            hits.append((score, chunk.content[:800]))
    if agent_id:
        agent_rows = (
            await db.execute(
                select(AgentKnowledge).where(
                    AgentKnowledge.agent_id == agent_id, AgentKnowledge.is_deleted.is_(False)
                ).limit(200)
            )
        ).scalars().all()
        for item in agent_rows:
            title_hits = sum(2 if t.lower() in item.title.lower() else 0 for t in terms)
            body_hits = sum(1 for t in terms if t.lower() in (item.content or "").lower())
            score = title_hits + body_hits
            if score:
                hits.append((score + 1, f"[{item.title} | {item.source_type}] {item.content[:1200]}"))
    hits.sort(key=lambda x: -x[0])
    if not hits:
        return f"知识库中未检索到与「{q}」相关的内容（当前分块数：{len(rows)}）。"
    return "\n\n".join(
        f"[命中 {score}] {content}" for score, content in hits[:max(1, min(10, int(limit)))]
    )


async def tool_search_agent_knowledge(db: AsyncSession, agent_id: str, query: str, limit: int = 5) -> str:
    """检索当前 Agent 专属知识（PDF/MD 报告模板与手动输入内容）。"""
    q = str(query or "").strip()
    if not q:
        raise ValueError("检索关键词不能为空")
    terms = [t for t in re.split(r"\s+|[,，、]+", q) if t][:8]
    rows = (
        await db.execute(
            select(AgentKnowledge).where(
                AgentKnowledge.agent_id == agent_id, AgentKnowledge.is_deleted.is_(False)
            ).limit(200)
        )
    ).scalars().all()
    hits = []
    for item in rows:
        haystack = f"{item.title} {item.content or ''}".lower()
        score = sum(2 if t.lower() in item.title.lower() else 0 for t in terms)
        score += sum(1 for t in terms if t.lower() in haystack)
        if score:
            hits.append((score, item))
    hits.sort(key=lambda x: -x[0])
    if not hits:
        return f"当前 Agent 的专属知识中未检索到与「{q}」相关的内容（知识条目数：{len(rows)}）。"
    return "\n\n".join(
        f"[命中 {score} | {k.title} | {k.source_type}] {k.content[:1200]}"
        for score, k in hits[:max(1, min(10, int(limit)))]
    )


async def tool_get_skill_spec(db: AsyncSession, name: str) -> str:
    rows = (await db.execute(select(Skill).where(Skill.status == "enabled"))).scalars().all()
    key = str(name or "").lower().replace("skill:", "")
    matched = [s for s in rows if key in s.name.lower() or key in (s.description or "").lower()]
    if not matched:
        return f"未找到名为「{name}」的 Skill。可用 Skill：{[s.name for s in rows]}"
    return "\n\n".join(
        f"Skill：{s.name} v{s.version}\n说明：{s.description}\n规范：{json.dumps(s.schema_json, ensure_ascii=False)[:2000]}"
        for s in matched
    )


def _extract_mcp_text(data: dict) -> str:
    result = data.get("result", data)
    if isinstance(result, dict) and "content" in result:
        parts = []
        for item in result["content"]:
            if isinstance(item, dict):
                parts.append(item.get("text") or json.dumps(item, ensure_ascii=False))
        return "\n".join(parts) or json.dumps(result, ensure_ascii=False)
    return json.dumps(result, ensure_ascii=False, default=str)


async def tool_mcp_call(
    db: AsyncSession, server: str, tool: str, arguments: dict[str, Any] | None = None
) -> str:
    rows = (await db.execute(select(McpServer))).scalars().all()
    key = str(server or "").lower()
    matched = next((s for s in rows if s.name.lower() == key or s.id == server), None)
    if not matched:
        raise ValueError(f"未找到 MCP Server「{server}」。已注册：{[s.name for s in rows]}")
    if not matched.endpoint.startswith("http"):
        raise ValueError(f"MCP Server「{matched.name}」未配置 HTTP 端点")
    _assert_public_url(matched.endpoint)
    payload = {
        "jsonrpc": "2.0",
        "id": int(time.time() * 1000),
        "method": "tools/call",
        "params": {"name": tool, "arguments": arguments or {}},
    }
    async with httpx.AsyncClient(timeout=get_settings().upstream_timeout_seconds) as client:
        resp = await client.post(
            matched.endpoint,
            json=payload,
            headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
        )
    if resp.status_code >= 400:
        raise ValueError(f"MCP 调用失败（HTTP {resp.status_code}）：{resp.text[:500]}")
    body = resp.text
    if "data: " in body:
        for line in body.splitlines():
            if line.startswith("data: "):
                try:
                    return _extract_mcp_text(json.loads(line[6:]))
                except json.JSONDecodeError:
                    continue
    return _extract_mcp_text(json.loads(body))


# --------------------------------------------------------------------------- #
# 工具注册表与统一执行入口
# --------------------------------------------------------------------------- #
def _schema(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required or []},
        },
    }


def builtin_tool_schemas() -> list[dict]:
    return [
        _schema(
            "calculator",
            "执行精确的数学表达式计算，支持四则运算、括号、幂运算及 sqrt/log/abs/round/min/max/sum 等函数。涉及数值计算时必须调用本工具，不要心算。",
            {"expression": {"type": "string", "description": "待求值的数学表达式，如 (128*37+256)/4"}},
            ["expression"],
        ),
        _schema(
            "analyze_text",
            "对 CSV、JSON 或文本做真实统计分析，输出行列数、数值列均值/最值/标准差、3σ 异常值、高频词与样本。",
            {
                "text": {"type": "string", "description": "要分析的 CSV/JSON/文本内容"},
                "format": {"type": "string", "enum": ["auto", "csv", "json", "text"], "description": "数据格式，默认 auto"},
                "title": {"type": "string", "description": "数据名称，便于标注来源"},
            },
            ["text"],
        ),
        _schema(
            "http_get",
            "访问公网 HTTP/HTTPS 网址并提取正文内容，用于获取公开资料与 API 数据；内网地址会被安全策略拒绝。",
            {"url": {"type": "string", "description": "完整的公网 http/https URL"}},
            ["url"],
        ),
        _schema(
            "list_files",
            "列出 Agent 工作区存储目录下的文件与大小，用于发现可用数据文件。",
            {"path": {"type": "string", "description": "相对子目录，留空表示根目录"}},
        ),
        _schema(
            "read_file",
            "读取 Agent 工作区中的文本/CSV/JSON/Markdown 文件内容。",
            {"path": {"type": "string", "description": "相对工作区根目录的文件路径"}},
            ["path"],
        ),
        _schema(
            "save_report",
            "把最终报告或中间结果真实写入工作区 reports 目录并返回文件路径。",
            {
                "title": {"type": "string", "description": "报告标题"},
                "content": {"type": "string", "description": "Markdown 报告正文"},
            },
            ["title", "content"],
        ),
        _schema(
            "search_knowledge",
            "在企业知识库分块中按关键词检索真实内容。",
            {"query": {"type": "string", "description": "检索关键词"}, "limit": {"type": "integer", "description": "返回条数，默认 5"}},
            ["query"],
        ),
        _schema(
            "search_agent_knowledge",
            "优先使用：检索当前 Agent 专属知识库中的 PDF/MD 报告模板与手动输入业务口径；涉及报告写作规范、指标口径时必选本工具。",
            {"query": {"type": "string", "description": "检索关键词"}, "limit": {"type": "integer", "description": "返回条数，默认 5"}},
            ["query"],
        ),
        _schema(
            "get_skill_spec",
            "查询企业已启用 Skill 的说明与规范定义。",
            {"name": {"type": "string", "description": "Skill 名称"}},
            ["name"],
        ),
    ]


async def build_tool_registry(
    db: AsyncSession, agent: Any, resources: list[Any]
) -> tuple[list[dict], dict[str, Callable[..., Any]]]:
    """构建当前 Agent 可用的真实工具 schema 与执行函数表。"""
    allowed = (agent.config_json or {}).get("tools")
    schemas = [s for s in builtin_tool_schemas() if not allowed or s["function"]["name"] in allowed]
    executors: dict[str, Callable[..., Any]] = {
        "calculator": tool_calculator,
        "analyze_text": tool_analyze_text,
        "http_get": tool_http_get,
        "list_files": tool_list_files,
        "read_file": tool_read_file,
        "save_report": tool_save_report,
        "search_knowledge": lambda query, limit=5: tool_search_knowledge(db, query, limit, agent.id),
        "search_agent_knowledge": lambda query, limit=5: tool_search_agent_knowledge(db, agent.id, query, limit),
        "get_skill_spec": lambda name: tool_get_skill_spec(db, name),
    }

    # 已注册 MCP Server 的具体工具直接暴露给模型，由后端执行真实 tools/call
    try:
        servers = (await db.execute(select(McpServer).where(McpServer.status == "online"))).scalars().all()
    except Exception:
        servers = []
    for server in servers:
        for item in server.tools_json or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            tool_name = f"mcp__{re.sub(r'[^A-Za-z0-9_-]+', '_', server.name)}__{item['name']}"
            if allowed and tool_name not in allowed:
                continue
            schemas.append({
                "type": "function",
                "function": {
                    "name": tool_name,
                    "description": f"[MCP:{server.name}] {item.get('description') or item['name']}",
                    "parameters": item.get("inputSchema") or {"type": "object", "properties": {}},
                },
            })
            def _make_runner(server_name: str, mcp_tool: str):
                async def _run(**kwargs):
                    return await tool_mcp_call(db, server_name, mcp_tool, kwargs)
                return _run

            executors[tool_name] = _make_runner(server.name, item["name"])

    return schemas, executors


async def execute_tool_call(
    executors: dict[str, Callable[..., Any]], name: str, arguments: dict[str, Any] | None
) -> tuple[str, bool]:
    """真实执行单个工具调用，返回 (结果文本, 是否成功)。"""
    fn = executors.get(name)
    if fn is None:
        return f"工具不存在：{name}。可用工具：{list(executors)}", False
    args = arguments or {}
    try:
        result = fn(**args)
        if hasattr(result, "__await__"):
            result = await result
        text = str(result)
        return text[:MAX_TEXT_CHARS], True
    except TypeError as exc:
        return f"工具 {name} 参数错误：{exc}", False
    except Exception as exc:
        logger.warning("tool_execution_failed", extra={"event": "tool_error", "tool": name, "error": str(exc)})
        return f"工具 {name} 执行失败：{exc}", False
