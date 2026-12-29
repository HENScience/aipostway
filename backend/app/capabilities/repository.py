from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import McpServer, Skill


class CapabilitiesRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_mcp(self) -> list[McpServer]:
        return list((await self.db.execute(select(McpServer).where(McpServer.is_deleted.is_(False)))).scalars().all())

    async def get_mcp(self, mcp_id: str) -> McpServer | None:
        return await self.db.get(McpServer, mcp_id)

    async def list_skills(self) -> list[Skill]:
        return list((await self.db.execute(select(Skill).where(Skill.is_deleted.is_(False)))).scalars().all())

    async def get_skill(self, skill_id: str) -> Skill | None:
        return await self.db.get(Skill, skill_id)

    async def save(self, obj) -> None:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
