from __future__ import annotations

from pathlib import Path

from app.audit.repository import AuditRepository
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.shared.deps import Principal

logger = get_logger("aipostway.audit")


class AuditService:
    def __init__(self, repo: AuditRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal) -> None:
        if not principal.has("audit:read"):
            raise ForbiddenError()

    async def list_tasks(
        self, principal: Principal, status: str | None = None, limit: int = 50, agent_id: str | None = None
    ) -> list[dict]:
        self._check(principal)
        tasks = await self.repo.list_tasks(status, limit, agent_id)
        return [self._serialize(t) for t in tasks]

    async def get_task(self, task_id: str, principal: Principal) -> dict:
        self._check(principal)
        task = await self.repo.get_task(task_id)
        if not task:
            raise NotFoundError("任务不存在")
        data = self._serialize(task)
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
        path = Path(task.output_doc_path)
        if not path.exists():
            raise NotFoundError("结果文档文件缺失")
        return path.name, path.read_text(encoding="utf-8")

    @staticmethod
    def _serialize(t) -> dict:
        return {
            "id": t.id,
            "agent_id": t.agent_id,
            "status": t.status,
            "input_text": t.input_text,
            "output_text": t.output_text,
            "tokens": t.tokens,
            "latency_ms": t.latency_ms,
            "error_message": t.error_message,
            "created_at": t.created_at.isoformat(),
        }
