from __future__ import annotations

from datetime import datetime

from sqlalchemy import delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentStep, AgentTask, ReportShare


class AuditRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    def _conditions(
        self,
        status: str | None,
        agent_id: str | None,
        session_id: str | None,
        created_from: datetime | None,
        created_to: datetime | None,
        keyword: str | None,
    ) -> list:
        conds = []
        if status:
            conds.append(AgentTask.status == status)
        if agent_id:
            conds.append(AgentTask.agent_id == agent_id)
        if session_id:
            conds.append(AgentTask.session_id.ilike(f"%{session_id}%"))
        if created_from:
            conds.append(AgentTask.created_at >= created_from)
        if created_to:
            conds.append(AgentTask.created_at <= created_to)
        if keyword:
            kw = f"%{keyword}%"
            conds.append(
                or_(
                    AgentTask.input_text.ilike(kw),
                    AgentTask.id.ilike(kw),
                    AgentTask.session_id.ilike(kw),
                )
            )
        return conds

    async def list_tasks(
        self,
        status: str | None = None,
        limit: int = 50,
        agent_id: str | None = None,
        session_id: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        keyword: str | None = None,
    ) -> list[AgentTask]:
        stmt = (
            select(AgentTask)
            .where(*self._conditions(status, agent_id, session_id, created_from, created_to, keyword))
            .order_by(desc(AgentTask.created_at), desc(AgentTask.id))
            .limit(min(limit, 200))
        )
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_tasks_paged(
        self,
        page: int = 1,
        page_size: int = 10,
        status: str | None = None,
        agent_id: str | None = None,
        session_id: str | None = None,
        created_from: datetime | None = None,
        created_to: datetime | None = None,
        keyword: str | None = None,
    ) -> tuple[list[AgentTask], int]:
        conds = self._conditions(status, agent_id, session_id, created_from, created_to, keyword)
        total = int(
            (await self.db.execute(select(func.count()).select_from(AgentTask).where(*conds))).scalar() or 0
        )
        stmt = (
            select(AgentTask)
            .where(*conds)
            .order_by(desc(AgentTask.created_at), desc(AgentTask.id))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        return list((await self.db.execute(stmt)).scalars().all()), total

    async def get_agent_names(self, agent_ids: set[str]) -> dict[str, str]:
        if not agent_ids:
            return {}
        rows = (
            await self.db.execute(select(Agent.id, Agent.name).where(Agent.id.in_(agent_ids)))
        ).all()
        return {str(aid): str(name) for aid, name in rows}

    async def get_task(self, task_id: str) -> AgentTask | None:
        return await self.db.get(AgentTask, task_id)

    async def get_steps(self, task_id: str) -> list[AgentStep]:
        return list(
            (await self.db.execute(select(AgentStep).where(AgentStep.task_id == task_id).order_by(AgentStep.step_no)))
            .scalars()
            .all()
        )

    async def delete_task(self, task: AgentTask) -> None:
        await self.db.execute(delete(AgentStep).where(AgentStep.task_id == task.id))
        await self.db.execute(delete(ReportShare).where(ReportShare.task_id == task.id))
        await self.db.delete(task)
        await self.db.commit()
