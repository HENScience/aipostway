"""Excel/CSV/JSON 数据文件与 PDF/MD 报告模板的真实解析。"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from pathlib import Path
from typing import Any

from app.agents.tools import _summarize_numbers, _to_float

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PARSE_CHARS = 200_000


def _decode_text(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _numeric_stats(rows: list[dict[str, Any]], fields: list[str]) -> dict[str, dict]:
    stats: dict[str, dict] = {}
    for field in fields:
        vals = [n for n in (_to_float(row.get(field)) for row in rows) if n is not None]
        if len(vals) >= max(1, len(rows) // 2):
            s = _summarize_numbers(vals)
            s["non_null"] = len(vals)
            stats[field] = s
    return stats


def _parse_csv(raw: bytes) -> tuple[list[dict[str, Any]], list[str], dict]:
    text = _decode_text(raw)
    sample = text[:4000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
        reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    except csv.Error:
        reader = csv.DictReader(io.StringIO(text))
    rows = [dict(r) for r in reader]
    fields = [f for f in (reader.fieldnames or []) if f]
    return rows, fields, {"format": "csv", "delimiter": reader.dialect.delimiter}


def _parse_json(raw: bytes) -> tuple[list[dict[str, Any]], list[str], dict]:
    data = json.loads(_decode_text(raw))
    items = data if isinstance(data, list) else [data]
    rows = [r for r in items if isinstance(r, dict)]
    fields = list(dict.fromkeys(k for r in rows for k in r.keys()))
    return rows, fields, {"format": "json", "records": len(items)}


def _parse_excel(raw: bytes, ext: str) -> tuple[list[dict[str, Any]], list[str], dict]:
    if ext == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        sheet = wb.active
        values = list(sheet.iter_rows(values_only=True))
        sheet_name = sheet.title
        wb.close()
    elif ext == ".xls":
        import xlrd

        book = xlrd.open_workbook(file_contents=raw)
        sheet = book.sheet_by_index(0)
        values = [sheet.row_values(r) for r in range(sheet.nrows)]
        sheet_name = sheet.name
    else:
        raise ValueError(f"不支持的表格格式：{ext}")
    if not values:
        return [], [], {"format": "excel", "sheet": sheet_name}
    headers = [str(v).strip() if v is not None else f"列{i + 1}" for i, v in enumerate(values[0])]
    rows = [
        {headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))}
        for row in values[1:]
        if any(v is not None and str(v).strip() for v in row)
    ]
    return rows, headers, {"format": "excel", "sheet": sheet_name}


def parse_tabular_rows(raw: bytes, filename: str) -> tuple[list[dict[str, Any]], list[str], dict]:
    """解析 Excel/CSV/JSON/TXT 数据文件，返回全部行、字段名与格式信息。"""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("文件超过 20MB 上限")
    ext = Path(filename).suffix.lower()
    if ext in (".csv", ".tsv", ".txt"):
        return _parse_csv(raw)
    if ext == ".json":
        return _parse_json(raw)
    if ext in (".xlsx", ".xls"):
        return _parse_excel(raw, ext)
    raise ValueError("仅支持 .xlsx / .xls / .csv / .tsv / .json / .txt 数据文件")


def parse_tabular_file(raw: bytes, filename: str) -> dict[str, Any]:
    """解析 Excel/CSV/JSON/TXT 数据文件，返回结构化摘要与可读文本预览。"""
    rows, fields, extra = parse_tabular_rows(raw, filename)
    numeric = _numeric_stats(rows, fields)
    preview = json.dumps(rows[:5], ensure_ascii=False, default=str)[:2500]
    return {
        "file_ext": Path(filename).suffix.lower(),
        "rows": len(rows),
        "columns": len(fields),
        "fields": fields,
        "numeric_stats": numeric,
        "preview": preview,
        **extra,
    }


def parse_document_text(raw: bytes, filename: str) -> tuple[str, str]:
    """解析 PDF/DOCX/MD/TXT 文档为纯文本，返回 (文本, 来源类型)。"""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("文件超过 20MB 上限")
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        pages = []
        for page in reader.pages[:120]:
            pages.append(page.extract_text() or "")
        text = "\n\n".join(pages)
        source_type = "pdf"
    elif ext == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(raw))
        lines = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        text = "\n".join(lines)
        source_type = "docx"
    elif ext in (".md", ".markdown", ".txt"):
        text = _decode_text(raw)
        source_type = "md"
    else:
        raise ValueError("知识文件仅支持 .pdf / .docx / .md / .markdown / .txt 文件")
    text = re.sub(r"\r\n?", "\n", text)
    return text[:MAX_PARSE_CHARS].strip(), source_type


def split_chunks(text: str, size: int = 1200) -> list[str]:
    normalized = re.sub(r"\n{3,}", "\n\n", text or "").strip()
    if not normalized:
        return []
    return [normalized[i:i + size] for i in range(0, len(normalized), size)]


def math_safe(value: float) -> float | None:
    return value if math.isfinite(value) else None
