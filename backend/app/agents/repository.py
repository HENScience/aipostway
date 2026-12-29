from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Agent, AgentResource, AgentSession, AgentStep, AgentTask


class AgentsRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_agents(self, org_id: str | None = None, agent_type: str | None = None) -> list[Agent]:
        stmt = select(Agent).where(Agent.is_deleted.is_(False))
        if org_id:
            stmt = stmt.where(Agent.org_id == org_id)
        if agent_type:
            stmt = stmt.where(Agent.type == agent_type)
        return list((await self.db.execute(stmt.order_by(desc(Agent.created_at)))).scalars().all())

    async def get_agent(self, agent_id: str) -> Agent | None:
        return await self.db.get(Agent, agent_id)

    async def get_resources(self, agent_id: str) -> list[AgentResource]:
        return list(
            (await self.db.execute(select(AgentResource).where(AgentResource.agent_id == agent_id)))
            .scalars()
            .all()
        )

    async def save(self, obj) -> None:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)

    async def get_task(self, task_id: str) -> AgentTask | None:
        return await self.db.get(AgentTask, task_id)

    async def list_tasks(self, status: str | None = None, limit: int = 50) -> list[AgentTask]:
        stmt = select(AgentTask).order_by(desc(AgentTask.created_at)).limit(min(limit, 200))
        if status:
            stmt = stmt.where(AgentTask.status == status)
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_steps(self, task_id: str) -> list[AgentStep]:
        return list(
            (await self.db.execute(select(AgentStep).where(AgentStep.task_id == task_id).order_by(AgentStep.step_no)))
            .scalars()
            .all()
        )

    async def append_step(self, step: AgentStep) -> None:
        self.db.add(step)
        await self.db.commit()

    async def list_sessions(
        self, agent_id: str, org_id: str | None = None, user_id: str | None = None, limit: int = 100
    ) -> list[AgentSession]:
        stmt = select(AgentSession).where(
            AgentSession.agent_id == agent_id, AgentSession.is_deleted.is_(False)
        )
        if org_id:
            stmt = stmt.where(AgentSession.org_id == org_id)
        if user_id:
            stmt = stmt.where(AgentSession.user_id == user_id)
        return list(
            (await self.db.execute(stmt.order_by(desc(AgentSession.last_active_at)).limit(min(limit, 200))))
            .scalars()
            .all()
        )

    async def get_session(self, session_id: str) -> AgentSession | None:
        return await self.db.get(AgentSession, session_id)

    async def list_session_tasks(self, session_id: str, limit: int = 100) -> list[AgentTask]:
        stmt = (
            select(AgentTask)
            .where(AgentTask.session_id == session_id)
            .order_by(AgentTask.created_at, AgentTask.id)
            .limit(min(limit, 200))
        )
        return list((await self.db.execute(stmt)).scalars().all())
