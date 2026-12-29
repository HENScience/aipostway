from __future__ import annotations

from datetime import datetime

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AgentStep, AgentTask


class AuditRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_tasks(
        self,
        status: str | None = None,
        limit: int = 50,
        agent_id: str | None = None,
        session_id: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
    ) -> list[AgentTask]:
        stmt = select(AgentTask).order_by(desc(AgentTask.created_at)).limit(min(limit, 200))
        if status:
            stmt = stmt.where(AgentTask.status == status)
        if agent_id:
            stmt = stmt.where(AgentTask.agent_id == agent_id)
        if session_id:
            stmt = stmt.where(AgentTask.session_id.ilike(f"%{session_id}%"))
        if created_from:
            stmt = stmt.where(AgentTask.created_at >= created_from)
        if created_to:
            stmt = stmt.where(AgentTask.created_at <= created_to)
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_task(self, task_id: str) -> AgentTask | None:
        return await self.db.get(AgentTask, task_id)

    async def get_steps(self, task_id: str) -> list[AgentStep]:
        return list(
            (await self.db.execute(select(AgentStep).where(AgentStep.task_id == task_id).order_by(AgentStep.step_no)))
            .scalars()
            .all()
        )
