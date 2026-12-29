from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ModelCatalog, Provider, ProviderKey


class ModelsRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_providers(self) -> list[Provider]:
        return list(
            (await self.db.execute(select(Provider).where(Provider.is_deleted.is_(False)))).scalars().all()
        )

    async def get_provider(self, provider_id: str) -> Provider | None:
        return await self.db.get(Provider, provider_id)

    async def get_keys(self, provider_id: str) -> list[ProviderKey]:
        return list(
            (
                await self.db.execute(
                    select(ProviderKey).where(
                        ProviderKey.provider_id == provider_id, ProviderKey.is_deleted.is_(False)
                    )
                )
            )
            .scalars()
            .all()
        )

    async def healthy_keys(self, provider_id: str) -> list[ProviderKey]:
        now = datetime.now(timezone.utc)
        keys = await self.get_keys(provider_id)
        out = []
        for k in keys:
            if k.status == "active" and (k.cooling_until is None or k.cooling_until <= now):
                out.append(k)
        return out

    async def get_models(self, provider_id: str | None = None) -> list[ModelCatalog]:
        stmt = select(ModelCatalog).where(ModelCatalog.is_deleted.is_(False))
        if provider_id:
            stmt = stmt.where(ModelCatalog.provider_id == provider_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def get_model_by_name(self, model_name: str) -> ModelCatalog | None:
        return (
            await self.db.execute(
                select(ModelCatalog).where(
                    ModelCatalog.model_name == model_name,
                    ModelCatalog.enabled.is_(True),
                    ModelCatalog.is_deleted.is_(False),
                )
            )
        ).scalars().first()

    async def get_model(self, model_id: str) -> ModelCatalog | None:
        return await self.db.get(ModelCatalog, model_id)

    async def save(self, obj) -> None:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
