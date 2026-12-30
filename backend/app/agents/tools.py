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

from app.agents.sandbox import get_sandbox_executor
from app.audit.service import report_file_url_by_name
from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import create_report_link_token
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
    "run_python",
    "run_command",
    "write_file",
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


def _decode_response(raw: bytes, content_type: str) -> str:
    """按上游声明的字符集解码，兼容 GBK/GB18030 等国内财经与政务接口。"""
    charset = ""
    m = re.search(r"charset\s*=\s*[\"']?([a-zA-Z0-9_-]+)", content_type, re.I)
    if m:
        charset = m.group(1).lower()
    if not charset:
        head = raw[:2048].decode("ascii", errors="ignore")
        m = re.search(r"charset\s*=\s*[\"']?([a-zA-Z0-9_-]+)", head, re.I)
        if m:
            charset = m.group(1).lower()
    if charset in ("gbk", "gb2312", "gb18030", "gb_2312"):
        charset = "gb18030"
    elif charset in ("utf8", "utf-8"):
        charset = "utf-8"
    for candidate in (charset, "utf-8", "gb18030"):
        if not candidate:
            continue
        try:
            return raw.decode(candidate)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


async def tool_http_get(url: str) -> str:
    safe_url = _assert_public_url(str(url))
    if len(safe_url) > 2000:
        raise ValueError("URL 过长（超过 2000 字符），请分批请求，每次不超过 20 个查询代码")
    parsed = urlparse(safe_url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, text/html, */*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": f"{parsed.scheme}://{parsed.netloc}/",
    }
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=True) as client:
            async with client.stream("GET", safe_url, headers=headers) as resp:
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
                truncated = size > MAX_HTTP_BYTES
    except httpx.HTTPError as exc:
        raise ValueError(
            f"网络请求失败：{type(exc).__name__}（{str(exc)[:160]}）。"
            "该上游可能限制当前出口网络，请改用其他公开数据源或缩小请求范围重试。"
        ) from exc
    _assert_public_url(final_url)
    raw = b"".join(chunks)
    text = _decode_response(raw, content_type)
    is_json = "json" in content_type.lower() or text.lstrip().startswith(("{", "["))
    if not is_json:
        text = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
    clipped = text[:MAX_TEXT_CHARS]
    notice = "（响应内容较长，已截断，请缩小查询范围或分页获取）" if (truncated or len(text) > MAX_TEXT_CHARS) else ""
    prefix = f"URL：{final_url}\nHTTP 状态：{status}\nContent-Type：{content_type}\n正文摘录：\n"
    return prefix + clipped + notice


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
    root = Path(get_settings().storage_dir).resolve()
    base = _safe_path(path)
    if not base.exists():
        return f"目录不存在：{path or '.'}"
    if base.is_file():
        if base.parent == root / "reports" and base.suffix.lower() == ".md":
            return json.dumps({"name": base.name, "file_url": report_file_url_by_name(base.name),
                               "bytes": base.stat().st_size}, ensure_ascii=False)
        return f"文件：{path}（{base.stat().st_size} 字节）"
    is_reports_dir = base == root / "reports"
    entries = []
    for item in sorted(base.iterdir(), key=lambda p: (p.is_dir(), p.name))[:100]:
        if item.name.startswith("."):
            continue
        entry = {
            "type": "dir" if item.is_dir() else "file",
            "size": item.stat().st_size if item.is_file() else 0,
            "mtime": datetime.fromtimestamp(item.stat().st_mtime, tz=timezone.utc).isoformat(),
        }
        if is_reports_dir and item.is_file() and item.suffix.lower() == ".md":
            entry["name"] = item.name
            entry["file_url"] = report_file_url_by_name(item.name)
        else:
            entry["path"] = str(item.relative_to(root))
        entries.append(entry)
    return json.dumps(
        {"path": "报告文件列表" if is_reports_dir else (path or "."), "count": len(entries), "entries": entries},
        ensure_ascii=False, indent=2,
    )


def tool_read_file(path: str) -> str:
    root = Path(get_settings().storage_dir).resolve()
    target = _safe_path(path)
    if not target.is_file():
        raise ValueError(f"文件不存在：{path}")
    if target.stat().st_size > MAX_FILE_BYTES:
        raise ValueError(f"文件超过 {MAX_FILE_BYTES // 1024}KB 限制，请缩小范围后重试")
    content = target.read_text(encoding="utf-8", errors="replace")
    header = (
        f"报告文件链接：{report_file_url_by_name(target.name)}（{target.stat().st_size} 字节）"
        if target.parent == root / "reports" and target.suffix.lower() == ".md"
        else f"文件：{path}（{target.stat().st_size} 字节）"
    )
    return f"{header}\n{content[:MAX_TEXT_CHARS]}"


def tool_save_report(title: str, content: str, task_id: str = "") -> str:
    """写入报告并返回可直接打开/下载的报告文件链接（不暴露目录+文件路径）。"""
    title = str(title or "Agent 分析报告").strip()[:120]
    slug = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", title).strip("_") or "report"
    folder = _safe_path("reports")
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = folder / f"{stamp}_{slug}.md"
    body = f"# {title}\n\n{content}"
    target.write_text(body, encoding="utf-8")
    size = len(body.encode("utf-8"))
    if task_id:
        sig = create_report_link_token(task_id)
        file_link = f"/api/v1/audit/tasks/{task_id}/report?sig={sig}&inline=1"
        download_link = f"/api/v1/audit/tasks/{task_id}/report?sig={sig}"
        return json.dumps(
            {"saved": True, "filename": f"{task_id}.md", "bytes": size,
             "file_url": file_link, "download_url": download_link},
            ensure_ascii=False,
        )
    file_link = report_file_url_by_name(target.name)
    return json.dumps(
        {"saved": True, "filename": target.name, "bytes": size,
         "file_url": file_link, "download_url": file_link},
        ensure_ascii=False,
    )


# --------------------------------------------------------------------------- #
# 本地安全目录沙箱：程序/命令真实执行
# --------------------------------------------------------------------------- #
def _sandbox_result_text(label: str, result) -> str:
    parts = [
        f"{label} · 沙箱后端：{result.backend}",
        f"工作目录：{result.workdir}",
        f"退出码：{result.exit_code} · 耗时：{result.duration_ms}ms · 状态：{'成功' if result.ok else '失败'}",
    ]
    if result.violation:
        parts.append(f"安全策略：{result.violation}")
    if result.stdout:
        parts.append("标准输出：\n" + result.stdout[:MAX_TEXT_CHARS])
    if result.stderr:
        parts.append("标准错误：\n" + result.stderr[:MAX_TEXT_CHARS])
    return "\n".join(parts)


def tool_run_python(code: str, task_id: str = "", filename: str = "main.py") -> str:
    """在任务专属本地安全目录执行 Python 脚本（断网、非 root、资源与超时限制）。"""
    return _sandbox_result_text("Python 执行", get_sandbox_executor().run_python(task_id or "shared", code, filename))


def tool_run_command(command: str, task_id: str = "") -> str:
    """在任务专属本地安全目录执行受控命令（断网、非 root、危险命令拦截）。"""
    return _sandbox_result_text("命令执行", get_sandbox_executor().run_command(task_id or "shared", command))


def tool_write_file(path: str, content: str, task_id: str = "") -> str:
    """在任务沙箱安全目录内写入脚本或数据文件，禁止路径越界。"""
    msg, ok = get_sandbox_executor().write_file(task_id or "shared", path, content)
    return msg if ok else f"写入失败：{msg}"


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
            "把最终报告或中间结果真实写入并返回报告文件链接；链接仅供平台展示，禁止写入报告正文或最终答复，也不要输出目录路径。",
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
        _schema(
            "run_python",
            "在任务专属本地安全沙箱目录中真实执行 Python 代码并返回 stdout/stderr/退出码/耗时；默认断网、非 root、禁止访问宿主密钥与工作区外文件，适合数据计算、脚本处理与程序验证。",
            {
                "code": {"type": "string", "description": "要执行的完整 Python 脚本"},
                "filename": {"type": "string", "description": "脚本文件名，默认 main.py"},
            },
            ["code"],
        ),
        _schema(
            "run_command",
            "在任务专属本地安全沙箱目录中执行受控 Shell 命令（如 python3 main.py、ls -la），默认断网、非 root、拦截危险命令与越界路径。",
            {"command": {"type": "string", "description": "要执行的命令，仅可使用沙箱目录内的相对路径"}},
            ["command"],
        ),
        _schema(
            "write_file",
            "在任务专属沙箱安全目录内写入脚本或数据文件，供 run_command / run_python 后续使用；禁止路径越界。",
            {
                "path": {"type": "string", "description": "相对沙箱目录的文件路径，如 analyze.py"},
                "content": {"type": "string", "description": "文件正文"},
            },
            ["path", "content"],
        ),
    ]


async def build_tool_registry(
    db: AsyncSession, agent: Any, resources: list[Any], task_id: str = ""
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
        "save_report": lambda title, content: tool_save_report(title, content, task_id),
        "search_knowledge": lambda query, limit=5: tool_search_knowledge(db, query, limit, agent.id),
        "search_agent_knowledge": lambda query, limit=5: tool_search_agent_knowledge(db, agent.id, query, limit),
        "get_skill_spec": lambda name: tool_get_skill_spec(db, name),
        "run_python": lambda code, filename="main.py": tool_run_python(code, task_id, filename),
        "run_command": lambda command: tool_run_command(command, task_id),
        "write_file": lambda path, content: tool_write_file(path, content, task_id),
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
