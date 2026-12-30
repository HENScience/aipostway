from __future__ import annotations

import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote

from app.audit.repository import AuditRepository
from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.core.redis import cache
from app.core.logging import get_logger
from app.core.security import create_report_file_token, create_report_link_token
from app.core.storage import MINIO_PREFIX, get_report_storage
from app.core.text_clean import sanitize_model_text
from app.shared.deps import Principal

logger = get_logger("aipostway.audit")

# 工作区报告相对路径（历史工具输出中常见），统一转换为可点击的文件链接
REPORT_PATH_RE = re.compile(r"(?<![\w/])reports/([^\s\"'`<>，,）)\]]+\.md)")
REPORT_MD_RE = re.compile(r"`?reports/([^\s\"'`<>，,）)\]]+\.md)`?")
# 平台签名报告链接（含长 JWT sig）：最终答复中只显示别名，不暴露原始长 URL
_REPORT_URL_PATH = (
    r"/api/v1/audit/(?:tasks/[^/\s\"'`<>，,）)\]]+/report"
    r"|reports/file/[^/\s\"'`<>，,）)\]]+)(?:\?[^\s\"'`<>，,）)\]]*)?"
)
REPORT_MD_LINK_RE = re.compile(r"\[[^\]]*\]\((" + _REPORT_URL_PATH + r")\)?")
REPORT_URL_RE = re.compile(r"(?<!\]\()(?<![\w/])" + _REPORT_URL_PATH)
_REPORT_MD_PATH_LINK_RE = re.compile(r"\[[^\]]*\]\(`?reports/[^)\s\"'`<>，,）)\]]+\.md`?\)")
_SELF_LINK_LABEL_RE = re.compile(
    r"[ \t]*(?:📄\s*)?\*{0,2}(?:报告文件链接|报告链接|报告文件)\*{0,2}\s*[:：]\s*(?=$|\n|\s|[，,。；;])"
)


def report_file_url(task_id: str) -> str | None:
    """生成带短期签名的报告文件链接，浏览器新标签页可直接打开或下载。"""
    return f"/api/v1/audit/tasks/{task_id}/report?sig={create_report_link_token(task_id)}"


def report_file_url_by_name(filename: str) -> str:
    """生成按报告文件名访问的短期签名文件链接。"""
    return f"/api/v1/audit/reports/file/{quote(filename)}?sig={create_report_file_token(filename)}"


def sanitize_report_paths(text: str | None) -> str | None:
    """清洗历史轨迹中的控制标记，并把 reports/xxx.md 目录路径替换为可直接打开的文件链接。"""
    if not text:
        return text
    cleaned = sanitize_model_text(text)
    if cleaned and "reports/" in cleaned:
        cleaned = REPORT_PATH_RE.sub(lambda m: report_file_url_by_name(m.group(1)), cleaned)
    return cleaned


def sanitize_report_markdown(text: str | None) -> str | None:
    """清洗 Markdown 答复中的控制标记，并把所有报告链接（含长签名 URL）统一显示为「报告文件链接」。"""
    if not text:
        return text
    cleaned = sanitize_model_text(text)
    if not cleaned:
        return cleaned
    if "reports/" in cleaned:
        cleaned = REPORT_MD_RE.sub(
            lambda m: f"[报告文件链接]({report_file_url_by_name(m.group(1))})", cleaned
        )
    # 将 [长URL](长URL) / [标题](长URL) 统一压缩为 [报告文件链接](长URL)
    cleaned = REPORT_MD_LINK_RE.sub(lambda m: f"[报告文件链接]({m.group(1)})", cleaned)
    # 正文中裸露的签名 URL 同样转成别名链接，保留可点击签名但不再显示长串
    cleaned = REPORT_URL_RE.sub(lambda m: f"[报告文件链接]({m.group(0)})", cleaned)
    # 去除别名链接前重复的「报告文件链接：」前缀
    cleaned = re.sub(r"\*{0,2}报告文件链接\*{0,2}\s*[:：]\s*(?=\[报告文件链接\]\()", "", cleaned)
    return cleaned


def strip_report_self_links(text: str | None) -> str | None:
    """移除文档/答复正文里指向报告文件自身的链接，避免文档内容包含当前文档链接。"""
    if not text:
        return text
    had_links = bool(
        REPORT_MD_LINK_RE.search(text) or REPORT_URL_RE.search(text) or REPORT_PATH_RE.search(text)
    )
    cleaned = REPORT_MD_LINK_RE.sub("", text)
    cleaned = _REPORT_MD_PATH_LINK_RE.sub("", cleaned)
    cleaned = REPORT_URL_RE.sub("", cleaned)
    cleaned = REPORT_PATH_RE.sub("", cleaned)
    cleaned = _SELF_LINK_LABEL_RE.sub("", cleaned)
    if had_links:
        cleaned = re.sub(r"[ \t]*(?:另见|参见|详见|与裸链|和裸链|以及)[ \t]*", "", cleaned)
        cleaned = re.sub(r"(?m)^[ \t]*[，,。；;、]+[ \t]*$", "", cleaned)
    cleaned = re.sub(r"(?m)^[ \t]*[-*+]\s*(?=\n|$)", "", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def safe_report_filename(filename: str) -> str:
    name = unquote(filename)
    if (
        not name
        or "/" in name
        or "\\" in name
        or ".." in name
        or not name.endswith(".md")
        or len(name) > 200
    ):
        raise ValidationError("报告文件名不合法")
    return name


def _parse_time(value: str | None, *, end_of_day: bool = False) -> datetime | None:
    if not value or not value.strip():
        return None
    raw = value.strip()
    try:
        if len(raw) == 10:
            dt = datetime.strptime(raw, "%Y-%m-%d")
            if end_of_day:
                dt = dt.replace(hour=23, minute=59, second=59, microsecond=999999)
            return dt.replace(tzinfo=timezone.utc)
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError as exc:
        raise ValidationError("时间格式不正确，请使用 YYYY-MM-DD 或 ISO 8601") from exc


class AuditService:
    def __init__(self, repo: AuditRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal) -> None:
        if not principal.has("audit:read"):
            raise ForbiddenError()

    async def list_tasks(
        self,
        principal: Principal,
        status: str | None = None,
        limit: int = 50,
        agent_id: str | None = None,
        session_id: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        keyword: str | None = None,
    ) -> list[dict]:
        self._check(principal)
        tasks = await self.repo.list_tasks(
            status=status,
            limit=limit,
            agent_id=agent_id,
            session_id=session_id,
            created_from=_parse_time(created_from),
            created_to=_parse_time(created_to, end_of_day=True),
            keyword=(keyword or "").strip() or None,
        )
        names = await self.repo.get_agent_names({t.agent_id for t in tasks})
        return [self._serialize(t, names.get(t.agent_id, "")) for t in tasks]

    async def list_tasks_paged(
        self,
        principal: Principal,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        agent_id: str | None = None,
        session_id: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        keyword: str | None = None,
    ) -> dict:
        self._check(principal)
        items, total = await self.repo.list_tasks_paged(
            page=page,
            page_size=page_size,
            status=status,
            agent_id=agent_id,
            session_id=session_id,
            created_from=_parse_time(created_from),
            created_to=_parse_time(created_to, end_of_day=True),
            keyword=(keyword or "").strip() or None,
        )
        names = await self.repo.get_agent_names({t.agent_id for t in items})
        return {
            "items": [self._serialize(t, names.get(t.agent_id, "")) for t in items],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": max(1, (total + page_size - 1) // page_size),
        }

    async def get_task(self, task_id: str, principal: Principal) -> dict:
        self._check(principal)
        task = await self.repo.get_task(task_id)
        if not task:
            raise NotFoundError("任务不存在")
        names = await self.repo.get_agent_names({task.agent_id})
        data = self._serialize(task, names.get(task.agent_id, ""))
        data["steps"] = [
            {
                "id": s.id, "step_no": s.step_no, "phase": s.phase,
                "status": s.status, "round": s.round, "tool_name": s.tool_name,
                "title": sanitize_report_paths(s.title or s.tool_name or s.phase),
                "thought": sanitize_report_paths(s.thought),
                "action": sanitize_report_paths(s.action),
                "observation": sanitize_report_paths(s.observation),
                "tokens": s.tokens, "latency_ms": s.latency_ms,
            }
            for s in await self.repo.get_steps(task_id)
        ]
        return data

    async def get_report(self, task_id: str, principal: Principal) -> tuple[str, str]:
        self._check(principal)
        task = await self.repo.get_task(task_id)
        if not task or not task.output_doc_path:
            raise NotFoundError("结果文档不存在")
        stored = task.output_doc_path
        if stored.startswith(MINIO_PREFIX):
            content = await get_report_storage().get_report(stored)
            if content is not None:
                return f"{task_id}.md", strip_report_self_links(content)
            # MinIO 不可用时回退本地副本
            fallback = Path(get_settings().storage_dir) / "reports" / f"{task_id}.md"
            if fallback.exists():
                return fallback.name, strip_report_self_links(fallback.read_text(encoding="utf-8"))
            raise NotFoundError("结果文档不可用")
        path = Path(stored)
        if not path.exists():
            raise NotFoundError("结果文档文件缺失")
        return path.name, strip_report_self_links(path.read_text(encoding="utf-8"))

    async def get_report_file(self, filename: str, principal: Principal) -> tuple[str, str]:
        """按文件名读取工作区中的报告（用于工具输出中的历史报告文件链接）。"""
        self._check(principal)
        name = safe_report_filename(filename)
        local = Path(get_settings().storage_dir) / "reports" / name
        if local.is_file():
            return name, strip_report_self_links(local.read_text(encoding="utf-8"))
        storage = get_report_storage()
        if storage.client:
            content = await storage.get_report(
                f"{MINIO_PREFIX}{storage.bucket}/reports/{name}"
            )
            if content is not None:
                return name, strip_report_self_links(content)
        raise NotFoundError("报告文件不存在或已被清理")

    async def delete_task(self, task_id: str, principal: Principal) -> None:
        self._check(principal)
        task = await self.repo.get_task(task_id)
        if not task:
            raise NotFoundError("任务不存在")
        if not principal.is_super_admin and task.org_id != principal.org_id:
            raise ForbiddenError("无权删除其他组织的任务")
        stored = task.output_doc_path
        await self.repo.delete_task(task)
        await cache.delete(f"aipostway:task_lock:{task_id}")
        # 清理报告文件副本：MinIO 对象 + 本地回退副本
        if stored and stored.startswith(MINIO_PREFIX):
            await get_report_storage().delete_report(stored)
        fallback = Path(get_settings().storage_dir) / "reports" / f"{task_id}.md"
        try:
            if fallback.exists():
                fallback.unlink()
        except OSError as exc:
            logger.warning("report_cleanup_failed", extra={"event": "report_cleanup_failed", "task_id": task_id, "error": str(exc)})
        sandbox_dir = Path(get_settings().storage_dir) / "sandbox" / task_id
        try:
            if sandbox_dir.exists():
                shutil.rmtree(sandbox_dir)
        except OSError as exc:
            logger.warning("sandbox_cleanup_failed", extra={"event": "sandbox_cleanup_failed", "task_id": task_id, "error": str(exc)})

    @staticmethod
    def _serialize(t, agent_name: str = "") -> dict:
        return {
            "id": t.id,
            "agent_id": t.agent_id,
            "agent_name": agent_name or "",
            "session_id": t.session_id,
            "status": t.status,
            "input_text": t.input_text,
            "output_text": sanitize_report_markdown(t.output_text),
            "tokens": t.tokens,
            "latency_ms": t.latency_ms,
            "error_message": t.error_message,
            "has_report": bool(t.output_doc_path),
            "report_url": report_file_url(t.id) if t.output_doc_path else None,
            "report_filename": f"{t.id}.md" if t.output_doc_path else None,
            "created_at": t.created_at.isoformat(),
        }
