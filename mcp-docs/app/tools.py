from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.shared import Pt
from pdfplumber import open as pdfplumber_open
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

from app.pathutil import clip, parse_pages, safe_path

FONT = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(FONT))


def _out(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _table_to_md(table: Any) -> str:
    rows = []
    for row in table.rows:
        cells = [c.text.replace("\n", " ").replace("|", "\\|").strip() for c in row.cells]
        rows.append("| " + " | ".join(cells) + " |")
    if not rows:
        return ""
    cols = len(rows[0].split("|")) - 2
    sep = "| " + " | ".join(["---"] * max(1, cols)) + " |"
    return "\n".join([rows[0], sep, *rows[1:]])


# --------------------------------------------------------------------------- #
# Word (.docx) 解析与编辑
# --------------------------------------------------------------------------- #
def parse_docx(path: str, include_tables: bool = True) -> str:
    p = safe_path(path)
    doc = Document(str(p))
    paragraphs = [f"[P{i}|{para.style.name}] {para.text}" for i, para in enumerate(doc.paragraphs)]
    parts = [
        f"文件：{p.name}",
        f"段落数：{len(doc.paragraphs)}，表格数：{len(doc.tables)}",
        "--- 正文 ---",
        "\n".join(paragraphs) if paragraphs else "（无段落）",
    ]
    if include_tables and doc.tables:
        for i, table in enumerate(doc.tables, 1):
            parts.append(f"--- 表格 {i}（{len(table.rows)} 行 × {len(table.columns)} 列）---")
            parts.append(_table_to_md(table))
    return _out({"path": str(p), "paragraphs": len(doc.paragraphs), "tables": len(doc.tables),
                 "text": clip("\n".join(parts))})


def _markdown_blocks(content: str) -> list[tuple[str, Any]]:
    """将简易 Markdown 转为 Word 块：(类型, 数据)。"""
    blocks: list[tuple[str, Any]] = []
    lines = content.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("#"):
            level = min(6, len(stripped) - len(stripped.lstrip("#")))
            blocks.append(("heading", (stripped.lstrip("#").strip(), level - 1)))
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines) and lines[i + 1].strip().startswith("|"):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(set(c) <= set("-: ") for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                blocks.append(("table", rows))
            continue
        if stripped.startswith(("- ", "* ", "+ ")):
            blocks.append(("bullet", stripped[2:]))
            i += 1
            continue
        numbered = stripped.split(". ", 1)
        if len(numbered) == 2 and numbered[0].isdigit():
            blocks.append(("number", numbered[1]))
            i += 1
            continue
        blocks.append(("paragraph", stripped))
        i += 1
    return blocks


def create_docx(path: str, content: str, title: str | None = None, overwrite: bool = False) -> str:
    p = safe_path(path, must_exist=False)
    if p.exists() and not overwrite:
        raise ValueError(f"文件已存在：{path}，如需覆盖请设置 overwrite=true")
    doc = Document()
    if title:
        doc.add_heading(title, level=0)
    blocks = _markdown_blocks(content or "")
    for kind, data in blocks:
        if kind == "heading":
            doc.add_heading(data[0], level=data[1])
        elif kind == "table":
            table = doc.add_table(rows=len(data), cols=max(len(r) for r in data))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            for r, row in enumerate(data):
                for c, val in enumerate(row):
                    if c < len(table.columns):
                        table.cell(r, c).text = val
        elif kind == "bullet":
            doc.add_paragraph(data, style="List Bullet")
        elif kind == "number":
            doc.add_paragraph(data, style="List Number")
        else:
            doc.add_paragraph(data)
    doc.save(str(p))
    return _out({"path": str(p), "size_bytes": p.stat().st_size, "blocks": len(blocks)})


def _replace_in_paragraph(para: Any, find: str, replace: str, replace_all: bool) -> int:
    text = "".join(run.text for run in para.runs)
    if not find or find not in text:
        return 0
    count = text.count(find) if replace_all else 1
    new_text = text.replace(find, replace, count)
    if para.runs:
        para.runs[0].text = new_text
        for run in para.runs[1:]:
            run.text = ""
    else:
        para.add_run(new_text)
    return count


def edit_docx(
    path: str,
    output_path: str | None = None,
    replacements: list[dict] | None = None,
    append_paragraphs: list[str] | None = None,
    prepend_paragraphs: list[str] | None = None,
    set_paragraphs: list[dict] | None = None,
    delete_paragraphs: list[int] | None = None,
    add_heading: dict | None = None,
    insert_table: dict | None = None,
) -> str:
    src = safe_path(path)
    target = safe_path(output_path, must_exist=False) if output_path else src
    doc = Document(str(src))
    changes: dict[str, int] = {}

    if replacements:
        n = 0
        for item in replacements:
            find = str(item.get("find", ""))
            repl = str(item.get("replace", ""))
            all_flag = bool(item.get("all", True))
            if not find:
                continue
            for para in doc.paragraphs:
                n += _replace_in_paragraph(para, find, repl, all_flag)
            for table in doc.tables:
                for row in table.rows:
                    for cell in row.cells:
                        for para in cell.paragraphs:
                            n += _replace_in_paragraph(para, find, repl, all_flag)
        changes["replacements"] = n

    if delete_paragraphs:
        total = len(doc.paragraphs)
        for idx in sorted({int(i) for i in delete_paragraphs}, reverse=True):
            if 0 <= idx < total:
                p_el = doc.paragraphs[idx]._element
                p_el.getparent().remove(p_el)
        changes["deleted_paragraphs"] = len(delete_paragraphs)

    if set_paragraphs:
        total = len(doc.paragraphs)
        for item in set_paragraphs:
            idx = int(item.get("index", -1))
            if 0 <= idx < total:
                para = doc.paragraphs[idx]
                if para.runs:
                    para.runs[0].text = str(item.get("text", ""))
                    for run in para.runs[1:]:
                        run.text = ""
                else:
                    para.add_run(str(item.get("text", "")))
        changes["updated_paragraphs"] = len(set_paragraphs)

    if prepend_paragraphs:
        first = doc.paragraphs[0] if doc.paragraphs else None
        for text in prepend_paragraphs:
            if first is not None:
                first.insert_paragraph_before(str(text))
            else:
                doc.add_paragraph(str(text))
        changes["prepended_paragraphs"] = len(prepend_paragraphs)

    if add_heading:
        doc.add_heading(str(add_heading.get("text", "")), level=int(add_heading.get("level", 1)))
        changes["headings"] = 1

    if append_paragraphs:
        for text in append_paragraphs:
            doc.add_paragraph(str(text))
        changes["appended_paragraphs"] = len(append_paragraphs)

    if insert_table:
        rows = insert_table.get("rows") or []
        if rows:
            cols = max(len(r) for r in rows)
            table = doc.add_table(rows=len(rows), cols=cols)
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, val in enumerate(row):
                    if c < cols:
                        table.cell(r, c).text = str(val)
            changes["table_rows"] = len(rows)

    doc.save(str(target))
    return _out({"path": str(target), "size_bytes": target.stat().st_size, "changes": changes})


# --------------------------------------------------------------------------- #
# PDF 解析与编辑
# --------------------------------------------------------------------------- #
def pdf_info(path: str) -> str:
    p = safe_path(path)
    reader = PdfReader(str(p))
    meta = {k: str(v) for k, v in (reader.metadata or {}).items()}
    sizes = [{"page": i + 1, "width": round(float(pg.mediabox.width), 1),
              "height": round(float(pg.mediabox.height), 1)} for i, pg in enumerate(reader.pages)]
    return _out({"path": str(p), "pages": len(reader.pages), "metadata": meta, "sizes": sizes[:20]})


def parse_pdf(path: str, pages: str | None = None, max_chars: int = 30000) -> str:
    p = safe_path(path)
    reader = PdfReader(str(p))
    index_list = parse_pages(pages, len(reader.pages))
    chunks = [f"文件：{p.name}", f"总页数：{len(reader.pages)}，本次提取：{len(index_list)} 页"]
    total = 0
    for idx in index_list:
        text = (reader.pages[idx].extract_text() or "").strip()
        total += len(text)
        chunks.append(f"--- 第 {idx + 1} 页 ---\n{text or '（无可提取文本，可能是扫描件）'}")
        if total > max_chars:
            chunks.append("（已达页数上限，剩余页未提取）")
            break
    return _out({"path": str(p), "pages": len(reader.pages), "text": clip("\n".join(chunks))})


def parse_pdf_tables(path: str, pages: str | None = None) -> str:
    p = safe_path(path)
    with pdfplumber_open(str(p)) as pdf:
        index_list = parse_pages(pages, len(pdf.pages))
        chunks = [f"文件：{p.name}", f"总页数：{len(pdf.pages)}"]
        table_count = 0
        for idx in index_list:
            tables = pdf.pages[idx].extract_tables() or []
            for ti, table in enumerate(tables, 1):
                table_count += 1
                rows = [["" if cell is None else str(cell).replace("\n", " ").replace("|", "\\|")
                         for cell in row] for row in table]
                if not rows:
                    continue
                md = ["| " + " | ".join(rows[0]) + " |",
                      "| " + " | ".join(["---"] * len(rows[0])) + " |"]
                md.extend("| " + " | ".join(row) + " |" for row in rows[1:])
                chunks.append(f"--- 第 {idx + 1} 页 表格 {ti} ---\n" + "\n".join(md))
        if not table_count:
            chunks.append("（未识别到表格）")
    return _out({"path": str(p), "tables": table_count, "text": clip("\n".join(chunks))})


def _wrap_line(text: str, size: float, max_width: float) -> list[str]:
    if not text:
        return [""]
    lines: list[str] = []
    current = ""
    for ch in text:
        if pdfmetrics.stringWidth(current + ch, FONT, size) > max_width and current:
            lines.append(current)
            current = ch
        else:
            current += ch
    if current:
        lines.append(current)
    return lines


def create_pdf(path: str, content: str, title: str | None = None, font_size: float = 11,
               overwrite: bool = False) -> str:
    p = safe_path(path, must_exist=False)
    if p.exists() and not overwrite:
        raise ValueError(f"文件已存在：{path}，如需覆盖请设置 overwrite=true")
    c = canvas.Canvas(str(p), pagesize=A4)
    width, height = A4
    margin = 56
    max_width = width - margin * 2
    y = height - margin
    size = max(8, min(28, float(font_size)))

    def draw(text: str, cur_size: float, leading: float) -> None:
        nonlocal y
        c.setFont(FONT, cur_size)
        for line in _wrap_line(text, cur_size, max_width):
            if y < margin:
                c.showPage()
                y = height - margin
                c.setFont(FONT, cur_size)
            c.drawString(margin, y, line)
            y -= leading

    if title:
        draw(str(title), size + 8, (size + 8) * 1.5)
        y -= 6
    blocks = _markdown_blocks(content or "")
    for kind, data in blocks:
        if kind == "heading":
            y -= 4
            draw(data[0], min(22, size + 4 - data[1]), (size + 4) * 1.5)
        elif kind == "table":
            for row in data:
                draw(" | ".join(row), size, size * 1.45)
        elif kind == "bullet":
            draw("• " + data, size, size * 1.5)
        elif kind == "number":
            draw("- " + data, size, size * 1.5)
        else:
            draw(data, size, size * 1.5)
            y -= 3
    c.save()
    return _out({"path": str(p), "size_bytes": p.stat().st_size, "blocks": len(blocks)})


def merge_pdfs(paths: list[str], output_path: str) -> str:
    if not paths:
        raise ValueError("paths 不能为空")
    target = safe_path(output_path, must_exist=False)
    writer = PdfWriter()
    for path in paths:
        reader = PdfReader(str(safe_path(path)))
        for page in reader.pages:
            writer.add_page(page)
    with target.open("wb") as fh:
        writer.write(fh)
    return _out({"path": str(target), "pages": len(writer.pages), "size_bytes": target.stat().st_size})


def split_pdf(path: str, output_path: str, start_page: int, end_page: int | None = None) -> str:
    src = safe_path(path)
    target = safe_path(output_path, must_exist=False)
    reader = PdfReader(str(src))
    end = end_page if end_page is not None else start_page
    if start_page < 1 or end > len(reader.pages) or start_page > end:
        raise ValueError(f"页码范围无效：{start_page}-{end}（共 {len(reader.pages)} 页）")
    writer = PdfWriter()
    for idx in range(start_page - 1, end):
        writer.add_page(reader.pages[idx])
    with target.open("wb") as fh:
        writer.write(fh)
    return _out({"path": str(target), "pages": len(writer.pages), "range": f"{start_page}-{end}",
                 "size_bytes": target.stat().st_size})


def rotate_pdf(path: str, output_path: str, degrees: int, pages: str | None = None) -> str:
    src = safe_path(path)
    target = safe_path(output_path, must_exist=False)
    reader = PdfReader(str(src))
    index_list = parse_pages(pages, len(reader.pages))
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i in index_list:
            page.rotate(int(degrees))
        writer.add_page(page)
    with target.open("wb") as fh:
        writer.write(fh)
    return _out({"path": str(target), "pages": len(writer.pages), "rotated": len(index_list),
                 "degrees": degrees})


def _overlay_for_page(width: float, height: float, text: str, *, x: float, y: float,
                      font_size: float, alpha: float, rotate: float = 0) -> Any:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setFillAlpha(alpha)
    c.setFillColorRGB(0.45, 0.45, 0.45)
    c.saveState()
    c.translate(x, y)
    c.rotate(rotate)
    c.setFont(FONT, font_size)
    c.drawCentredString(0, 0, text)
    c.restoreState()
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def watermark_pdf(path: str, output_path: str, text: str, font_size: float = 40,
                  opacity: float = 0.18) -> str:
    src = safe_path(path)
    target = safe_path(output_path, must_exist=False)
    reader = PdfReader(str(src))
    writer = PdfWriter()
    for page in reader.pages:
        w, h = float(page.mediabox.width), float(page.mediabox.height)
        mark = _overlay_for_page(w, h, text, x=w / 2, y=h / 2, font_size=font_size,
                                 alpha=opacity, rotate=35)
        page.merge_page(mark)
        writer.add_page(page)
    with target.open("wb") as fh:
        writer.write(fh)
    return _out({"path": str(target), "pages": len(writer.pages), "watermark": text})


def add_pdf_text(path: str, output_path: str, text: str, page: int,
                 x: float = 72, y: float = 720, font_size: float = 12) -> str:
    src = safe_path(path)
    target = safe_path(output_path, must_exist=False)
    reader = PdfReader(str(src))
    idx = int(page) - 1
    if idx < 0 or idx >= len(reader.pages):
        raise ValueError(f"页码无效：{page}（共 {len(reader.pages)} 页）")
    writer = PdfWriter()
    for i, pg in enumerate(reader.pages):
        if i == idx:
            w, h = float(pg.mediabox.width), float(pg.mediabox.height)
            mark = _overlay_for_page(w, h, text, x=float(x), y=float(y),
                                     font_size=font_size, alpha=1.0)
            pg.merge_page(mark)
        writer.add_page(pg)
    with target.open("wb") as fh:
        writer.write(fh)
    return _out({"path": str(target), "page": page, "text": text})
