from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from app.audit.repository import AuditRepository
from app.core.config import get_settings
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.core.redis import cache
from app.core.logging import get_logger
from app.core.storage import MINIO_PREFIX, get_report_storage
from app.shared.deps import Principal

logger = get_logger("aipostway.audit")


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
                "thought": s.thought, "action": s.action, "observation": s.observation,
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
                return f"{task_id}.md", content
            # MinIO 不可用时回退本地副本
            fallback = Path(get_settings().storage_dir) / "reports" / f"{task_id}.md"
            if fallback.exists():
                return fallback.name, fallback.read_text(encoding="utf-8")
            raise NotFoundError("MinIO 中的结果文档不可用")
        path = Path(stored)
        if not path.exists():
            raise NotFoundError("结果文档文件缺失")
        return path.name, path.read_text(encoding="utf-8")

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

    @staticmethod
    def _serialize(t, agent_name: str = "") -> dict:
        return {
            "id": t.id,
            "agent_id": t.agent_id,
            "agent_name": agent_name or "",
            "session_id": t.session_id,
            "status": t.status,
            "input_text": t.input_text,
            "output_text": t.output_text,
            "tokens": t.tokens,
            "latency_ms": t.latency_ms,
            "error_message": t.error_message,
            "has_report": bool(t.output_doc_path),
            "report_storage": "minio" if (t.output_doc_path or "").startswith(MINIO_PREFIX) else "local",
            "created_at": t.created_at.isoformat(),
        }
