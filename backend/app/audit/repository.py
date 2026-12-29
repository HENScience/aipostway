from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentStep, AgentTask


class AuditRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_tasks(
        self, status: str | None = None, limit: int = 50, agent_id: str | None = None
    ) -> list[AgentTask]:
        from sqlalchemy import desc
        stmt = select(AgentTask).order_by(desc(AgentTask.created_at)).limit(min(limit, 200))
        if status:
            stmt = stmt.where(AgentTask.status == status)
        if agent_id:
            stmt = stmt.where(AgentTask.agent_id == agent_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_task(self, task_id: str) -> AgentTask | None:
        return await self.db.get(AgentTask, task_id)

    async def get_steps(self, task_id: str) -> list[AgentStep]:
        return list(
            (await self.db.execute(select(AgentStep).where(AgentStep.task_id == task_id).order_by(AgentStep.step_no)))
            .scalars()
            .all()
        )
