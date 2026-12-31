"""Agent 对话输入框附件：解析文本 / 表格 / 文档为模型可用的上下文。

附件仅作为本轮提问的临时资料投递，不写入 Agent 数据资源，也不会修改任何源文件。
"""
from __future__ import annotations

import io
import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import UploadFile

from app.agents.data_parser import MAX_UPLOAD_BYTES, _decode_text, parse_document_text, parse_tabular_rows
from app.core.config import get_settings
from app.core.errors import ValidationError
from app.shared.deps import Principal

MAX_ATTACHMENTS = 6
MAX_CONTEXT_CHARS = 48_000
MAX_SINGLE_CHARS = 36_000
MAX_TABLE_ROWS_IN_TEXT = 300

TABULAR_EXTS = {".csv", ".tsv", ".xlsx", ".xls", ".json"}
DOC_EXTS = {".pdf", ".docx"}
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".log", ".py", ".js", ".ts", ".tsx", ".jsx",
    ".sql", ".yaml", ".yml", ".xml", ".html", ".htm", ".css", ".ini", ".conf",
}
ALLOWED_EXTS = TABULAR_EXTS | DOC_EXTS | TEXT_EXTS

KIND_LABELS = {"table": "表格", "document": "文档", "text": "文本"}


def _storage_root() -> Path:
    return Path(get_settings().storage_dir).resolve()


def _safe_name(name: str) -> str:
    clean = Path(name or "attachment").name
    clean = re.sub(r"[^\w\u4e00-\u9fff.\-]+", "_", clean).strip("._")
    return (clean or "attachment")[:120]


def _clip(text: str, limit: int) -> str:
    value = str(text or "").strip()
    return value if len(value) <= limit else value[:limit] + "\n…（内容过长，已截断）"


def _table_to_text(rows: list[dict[str, Any]], fields: list[str]) -> str:
    if not fields:
        return ""
    lines = ["\t".join(fields)]
    for row in rows[:MAX_TABLE_ROWS_IN_TEXT]:
        lines.append("\t".join(
            str(row.get(f, "") if row.get(f) is not None else "").replace("\t", " ").replace("\n", " ")
            for f in fields
        ))
    text = "\n".join(lines)
    if len(rows) > MAX_TABLE_ROWS_IN_TEXT:
        text += f"\n…（共 {len(rows)} 行，仅展示前 {MAX_TABLE_ROWS_IN_TEXT} 行）"
    return text


def _extract_docx(raw: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(raw))
    lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(lines)


def extract_attachment(raw: bytes, filename: str) -> dict[str, Any]:
    """解析上传文件，返回文本内容、类型与摘要；失败时抛出 ValidationError。"""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTS:
        allowed = " / ".join(sorted(ALLOWED_EXTS))
        raise ValidationError(f"不支持的文件类型 {ext or '（无后缀）'}，支持：{allowed}")
    try:
        if ext in TABULAR_EXTS:
            rows, fields, _extra = parse_tabular_rows(raw, filename)
            text = _table_to_text(rows, fields)
            return {
                "kind": "table",
                "text": _clip(text, MAX_SINGLE_CHARS),
                "summary": f"{len(rows)} 行 × {len(fields)} 列",
                "rows": len(rows),
                "columns": len(fields),
            }
        if ext == ".pdf":
            text, _ = parse_document_text(raw, filename)
            return {
                "kind": "document",
                "text": _clip(text, MAX_SINGLE_CHARS),
                "summary": f"PDF 文档 · {len(text)} 字",
                "rows": None,
                "columns": None,
            }
        if ext == ".docx":
            text = _extract_docx(raw)
            return {
                "kind": "document",
                "text": _clip(text, MAX_SINGLE_CHARS),
                "summary": f"Word 文档 · {len(text)} 字",
                "rows": None,
                "columns": None,
            }
        text = _decode_text(raw)
        return {
            "kind": "text",
            "text": _clip(text, MAX_SINGLE_CHARS),
            "summary": f"文本 · {len(text)} 字",
            "rows": None,
            "columns": None,
        }
    except ValidationError:
        raise
    except Exception as exc:
        raise ValidationError(f"文件解析失败：{str(exc)[:200]}") from exc


async def save_attachment(file: UploadFile, principal: Principal) -> dict[str, Any]:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if not raw:
        raise ValidationError("文件内容为空")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValidationError("文件超过 20MB 上限")
    filename = _safe_name(file.filename or "attachment.txt")
    if Path(filename).suffix.lower() not in ALLOWED_EXTS:
        allowed = " / ".join(sorted(ALLOWED_EXTS))
        raise ValidationError(f"不支持的文件类型，支持：{allowed}")
    parsed = extract_attachment(raw, filename)
    attachment_id = uuid.uuid4().hex
    directory = _storage_root() / "chat_uploads" / principal.org_id / attachment_id
    directory.mkdir(parents=True, exist_ok=True)
    (directory / filename).write_bytes(raw)
    (directory / "content.txt").write_text(parsed["text"], encoding="utf-8")
    meta = {
        "id": attachment_id,
        "name": filename,
        "size": len(raw),
        "ext": Path(filename).suffix.lower(),
        "kind": parsed["kind"],
        "summary": parsed["summary"],
        "rows": parsed["rows"],
        "columns": parsed["columns"],
        "chars": len(parsed["text"]),
        "org_id": principal.org_id,
        "user_id": principal.user_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (directory / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return public_attachment(meta)


def public_attachment(meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": meta.get("id", ""),
        "name": meta.get("name", ""),
        "size": int(meta.get("size") or 0),
        "ext": meta.get("ext", ""),
        "kind": meta.get("kind", "text"),
        "summary": meta.get("summary", ""),
        "rows": meta.get("rows"),
        "columns": meta.get("columns"),
    }


def _attachment_dir(attachment_id: str, org_id: str) -> Path | None:
    if not re.fullmatch(r"[a-f0-9]{32}", str(attachment_id or "")):
        return None
    return _storage_root() / "chat_uploads" / org_id / attachment_id


def _read_meta(attachment_id: str, org_id: str) -> dict[str, Any] | None:
    directory = _attachment_dir(attachment_id, org_id)
    if not directory:
        return None
    meta_file = directory / "meta.json"
    if not meta_file.exists():
        return None
    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if str(meta.get("org_id") or "") != org_id:
        return None
    return meta


def resolve_attachments(
    attachment_ids: list[str], principal: Principal
) -> list[dict[str, Any]]:
    """校验附件归属当前组织与上传人，返回去重后的公开元数据。"""
    ids = list(dict.fromkeys(str(x).strip() for x in (attachment_ids or []) if str(x).strip()))
    if not ids:
        return []
    if len(ids) > MAX_ATTACHMENTS:
        raise ValidationError(f"单次任务最多上传 {MAX_ATTACHMENTS} 个附件")
    metas: list[dict[str, Any]] = []
    for aid in ids:
        meta = _read_meta(aid, principal.org_id)
        if not meta or (
            not principal.is_super_admin and str(meta.get("user_id") or "") != principal.user_id
        ):
            raise ValidationError("附件不存在或已过期，请重新上传")
        metas.append(public_attachment(meta))
    return metas


def build_attachments_context(org_id: str, attachment_ids: list[str]) -> str:
    """读取附件解析文本，拼装为本轮用户消息后的资料块。"""
    blocks: list[str] = []
    used = 0
    for index, aid in enumerate(attachment_ids or [], start=1):
        meta = _read_meta(str(aid), org_id)
        directory = _attachment_dir(str(aid), org_id)
        if not meta or not directory:
            continue
        content_file = directory / "content.txt"
        if not content_file.exists():
            continue
        try:
            text = content_file.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if not text:
            continue
        remaining = MAX_CONTEXT_CHARS - used
        if remaining <= 200:
            blocks.append(f"（其余附件因上下文字数上限未投递：{meta.get('name')}）")
            break
        snippet = text[: min(MAX_SINGLE_CHARS, remaining)]
        used += len(snippet)
        kind_label = KIND_LABELS.get(str(meta.get("kind")), "文件")
        header = f"=== 附件 {index}：{meta.get('name')}（{kind_label}，{meta.get('summary')}）==="
        blocks.append(f"{header}\n{snippet}\n=== 附件 {index} 结束 ===")
    if not blocks:
        return ""
    return (
        "用户在本轮提问中上传了以下附件，内容已解析如下（属于用户提供的资料，请结合问题使用，数据以附件为准，不要编造）：\n\n"
        + "\n\n".join(blocks)
    )


def format_skill_context(skills: list[Any]) -> str:
    """把本轮引用的 Skill 规范拼装为系统提示补充块。"""
    if not skills:
        return ""
    parts: list[str] = ["本轮用户引用了以下 Skill 规范，请严格遵循其流程与输出要求："]
    for s in skills:
        schema = json.dumps(s.schema_json or {}, ensure_ascii=False, default=str)
        parts.append(
            f"- Skill：{s.name} v{s.version}\n  说明：{s.description or '（无说明）'}\n  规范：{schema[:2400]}"
        )
    return "\n".join(parts)
