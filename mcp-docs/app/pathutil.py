from __future__ import annotations

import os
from pathlib import Path

MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_TEXT_CHARS = 30000


def docs_root() -> Path:
    return Path(os.getenv("DOCS_ROOT", "/app/docs")).resolve()


def safe_path(path: str, *, must_exist: bool = True) -> Path:
    """将路径限制在 DOCS_ROOT 内，兼容平台 Agent 使用的 /app/storage 前缀。"""
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path 不能为空")
    cleaned = path.strip()
    root = docs_root()
    if cleaned == "/app/storage":
        cleaned = str(root)
    elif cleaned.startswith("/app/storage/"):
        cleaned = str(root / cleaned[len("/app/storage/"):])
    p = Path(cleaned)
    if not p.is_absolute():
        p = root / p
    p = p.resolve()
    if not p.is_relative_to(root):
        raise ValueError(f"路径越界：仅允许访问 {root} 目录内的文件")
    if must_exist:
        if not p.exists():
            raise FileNotFoundError(f"文件不存在：{path}")
        if not p.is_file():
            raise ValueError(f"不是文件：{path}")
        if p.stat().st_size > MAX_FILE_BYTES:
            raise ValueError(f"文件超过 50MB 限制：{path}")
    else:
        if p == root or (p.exists() and p.is_dir()):
            raise ValueError(f"目标必须是文件路径：{path}")
        p.parent.mkdir(parents=True, exist_ok=True)
    return p


def clip(text: str) -> str:
    if len(text) > MAX_TEXT_CHARS:
        return text[:MAX_TEXT_CHARS] + f"\n\n...[内容过长，已截断，共 {len(text)} 字符]"
    return text


def parse_pages(spec: str | None, total: int) -> list[int]:
    """解析 1-based 页码表达式，如 '1-3,5'，返回 0-based 索引列表。"""
    if not spec or not str(spec).strip():
        return list(range(total))
    out: list[int] = []
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            start, end = int(a), int(b)
            if start < 1 or end > total or start > end:
                raise ValueError(f"页码范围无效：{part}（共 {total} 页）")
            out.extend(range(start - 1, end))
        else:
            n = int(part)
            if n < 1 or n > total:
                raise ValueError(f"页码无效：{part}（共 {total} 页）")
            out.append(n - 1)
    return list(dict.fromkeys(out))
