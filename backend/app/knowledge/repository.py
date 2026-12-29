from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeBase, KnowledgeDocument


class KnowledgeRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_bases(self) -> list[KnowledgeBase]:
        return list((await self.db.execute(select(KnowledgeBase).where(KnowledgeBase.is_deleted.is_(False)))).scalars().all())

    async def get_base(self, kb_id: str) -> KnowledgeBase | None:
        return await self.db.get(KnowledgeBase, kb_id)

    async def list_documents(self, kb_id: str) -> list[KnowledgeDocument]:
        return list(
            (await self.db.execute(select(KnowledgeDocument).where(KnowledgeDocument.kb_id == kb_id)))
            .scalars()
            .all()
        )

    async def save(self, obj) -> None:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
