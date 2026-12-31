from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app import tools

app = FastAPI(title="AIPostway Document Tools MCP Server", version="1.0.0")


def _schema(name: str, description: str, properties: dict, required: list[str] | None = None) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties, "required": required or []},
    }


S = {"type": "string"}
B = {"type": "boolean"}
N = {"type": "integer"}
F = {"type": "number"}
SA = {"type": "array", "items": S}
PATH_NOTE = "文件路径：相对路径或 /app/docs/... 下的路径；也兼容平台 Agent 的 /app/storage/... 前缀。"

TOOLS = [
    _schema(
        "parse_docx",
        "解析 Word(.docx) 文件，提取全部段落文本（含段落索引与样式）及表格 Markdown，用于读取文档内容。" + PATH_NOTE,
        {"path": {**S, "description": "Word 文件路径"},
         "include_tables": {**B, "description": "是否提取表格，默认 true"}},
        ["path"],
    ),
    _schema(
        "create_docx",
        "从 Markdown/纯文本创建 Word(.docx) 文件，支持标题(#)、无序列表(-)、有序列表(1.)和 Markdown 表格。" + PATH_NOTE,
        {"path": {**S, "description": "输出 .docx 路径"},
         "content": {**S, "description": "Markdown 或纯文本内容"},
         "title": {**S, "description": "可选文档标题"},
         "overwrite": {**B, "description": "文件已存在时是否覆盖，默认 false"}},
        ["path", "content"],
    ),
    _schema(
        "edit_docx",
        "编辑已有 Word(.docx) 文件：全文替换文本、按索引修改/删除段落、追加/前置段落、追加标题与表格；不传 output_path 则原地保存。" + PATH_NOTE,
        {"path": {**S, "description": "源 .docx 路径"},
         "output_path": {**S, "description": "另存为路径，默认覆盖原文件"},
         "replacements": {"type": "array", "description": "替换规则 [{\"find\":\"原文\",\"replace\":\"新文\",\"all\":true}]",
                          "items": {"type": "object", "properties": {"find": S, "replace": S, "all": B}}},
         "append_paragraphs": {**SA, "description": "追加到文末的段落列表"},
         "prepend_paragraphs": {**SA, "description": "插入到文首的段落列表"},
         "set_paragraphs": {"type": "array", "description": "按 0-based 索引改写段落 [{\"index\":0,\"text\":\"新内容\"}]",
                            "items": {"type": "object", "properties": {"index": N, "text": S}}},
         "delete_paragraphs": {"type": "array", "items": N, "description": "要删除的 0-based 段落索引"},
         "add_heading": {"type": "object", "properties": {"text": S, "level": N}, "description": "追加标题"},
         "insert_table": {"type": "object", "properties": {"rows": {"type": "array", "items": SA}},
                          "description": "追加表格，rows 为二维字符串数组"}},
        ["path"],
    ),
    _schema(
        "pdf_info",
        "查看 PDF 文件页数、元数据与页面尺寸。" + PATH_NOTE,
        {"path": {**S, "description": "PDF 文件路径"}},
        ["path"],
    ),
    _schema(
        "parse_pdf",
        "提取 PDF 每页文本内容（按页标注），用于读取 PDF 文档；扫描件无文本时会提示。" + PATH_NOTE,
        {"path": {**S, "description": "PDF 文件路径"},
         "pages": {**S, "description": "1-based 页码范围，如 '1-3,5'，留空表示全部"},
         "max_chars": {**N, "description": "最大返回字符数，默认 30000"}},
        ["path"],
    ),
    _schema(
        "parse_pdf_tables",
        "识别并提取 PDF 中的表格，以 Markdown 表格形式返回。" + PATH_NOTE,
        {"path": {**S, "description": "PDF 文件路径"},
         "pages": {**S, "description": "1-based 页码范围，如 '1-3,5'，留空表示全部"}},
        ["path"],
    ),
    _schema(
        "create_pdf",
        "从 Markdown/纯文本生成 PDF 文件，内置中文字体支持，支持标题、列表和表格行。" + PATH_NOTE,
        {"path": {**S, "description": "输出 PDF 路径"},
         "content": {**S, "description": "Markdown 或纯文本内容"},
         "title": {**S, "description": "可选文档标题"},
         "font_size": {**F, "description": "正文字号，默认 11"},
         "overwrite": {**B, "description": "文件已存在时是否覆盖，默认 false"}},
        ["path", "content"],
    ),
    _schema(
        "merge_pdfs",
        "按顺序合并多个 PDF 文件为一个 PDF。" + PATH_NOTE,
        {"paths": {"type": "array", "items": S, "description": "待合并 PDF 路径列表"},
         "output_path": {**S, "description": "合并后输出路径"}},
        ["paths", "output_path"],
    ),
    _schema(
        "split_pdf",
        "按 1-based 页码范围拆分 PDF 并保存为新文件。" + PATH_NOTE,
        {"path": {**S, "description": "源 PDF 路径"},
         "output_path": {**S, "description": "输出 PDF 路径"},
         "start_page": {**N, "description": "起始页码（从 1 开始）"},
         "end_page": {**N, "description": "结束页码（含），默认等于 start_page"}},
        ["path", "output_path", "start_page"],
    ),
    _schema(
        "rotate_pdf",
        "旋转 PDF 指定页面角度（90/180/270）。" + PATH_NOTE,
        {"path": {**S, "description": "源 PDF 路径"},
         "output_path": {**S, "description": "输出 PDF 路径"},
         "degrees": {**N, "description": "旋转角度，如 90、180、270"},
         "pages": {**S, "description": "1-based 页码范围，留空表示全部"}},
        ["path", "output_path", "degrees"],
    ),
    _schema(
        "watermark_pdf",
        "为 PDF 每页添加倾斜文字水印（支持中文）。" + PATH_NOTE,
        {"path": {**S, "description": "源 PDF 路径"},
         "output_path": {**S, "description": "输出 PDF 路径"},
         "text": {**S, "description": "水印文字"},
         "font_size": {**F, "description": "水印字号，默认 40"},
         "opacity": {**F, "description": "透明度 0~1，默认 0.18"}},
        ["path", "output_path", "text"],
    ),
    _schema(
        "add_pdf_text",
        "在 PDF 指定页的坐标位置叠加一段文字（支持中文），用于批注/编辑。" + PATH_NOTE,
        {"path": {**S, "description": "源 PDF 路径"},
         "output_path": {**S, "description": "输出 PDF 路径"},
         "text": {**S, "description": "要叠加的文字"},
         "page": {**N, "description": "1-based 页码"},
         "x": {**F, "description": "横坐标，默认 72"},
         "y": {**F, "description": "纵坐标（自底向上），默认 720"},
         "font_size": {**F, "description": "字号，默认 12"}},
        ["path", "output_path", "text", "page"],
    ),
]

TOOL_FUNCS: dict[str, Any] = {
    "parse_docx": tools.parse_docx,
    "create_docx": tools.create_docx,
    "edit_docx": tools.edit_docx,
    "pdf_info": tools.pdf_info,
    "parse_pdf": tools.parse_pdf,
    "parse_pdf_tables": tools.parse_pdf_tables,
    "create_pdf": tools.create_pdf,
    "merge_pdfs": tools.merge_pdfs,
    "split_pdf": tools.split_pdf,
    "rotate_pdf": tools.rotate_pdf,
    "watermark_pdf": tools.watermark_pdf,
    "add_pdf_text": tools.add_pdf_text,
}


def _error(rid: Any, code: int, message: str) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}})


@app.get("/health")
async def health():
    return {"status": "ok", "tools": len(TOOLS)}


@app.post("/mcp")
@app.post("/")
async def mcp(request: Request):
    try:
        payload = await request.json()
    except Exception:
        return _error(None, -32700, "Parse error")
    if not isinstance(payload, dict):
        return _error(None, -32600, "Invalid Request")
    method = payload.get("method")
    rid = payload.get("id")
    params = payload.get("params") or {}

    if str(method).startswith("notifications/"):
        return Response(status_code=202)

    if method == "initialize":
        result = {
            "protocolVersion": "2025-03-26",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "aipostway-doc-tools", "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = TOOL_FUNCS.get(name)
        if not fn:
            return _error(rid, -32602, f"未知工具：{name}")
        try:
            text = fn(**args)
            result = {"content": [{"type": "text", "text": str(text)}], "isError": False}
        except TypeError as exc:
            result = {"content": [{"type": "text", "text": f"参数错误：{exc}"}], "isError": True}
        except Exception as exc:
            result = {"content": [{"type": "text", "text": f"工具执行失败：{type(exc).__name__}: {exc}"}],
                      "isError": True}
    else:
        return _error(rid, -32601, f"Method not found: {method}")
    return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": result})
