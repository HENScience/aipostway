from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import cache
from app.models import Membership, Role, User


class AuthRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_user_by_email(self, email: str) -> User | None:
        return (
            await self.db.execute(select(User).where(User.email == email.lower(), User.is_deleted.is_(False)))
        ).scalar_one_or_none()

    async def get_user_by_id(self, user_id: str) -> User | None:
        return await self.db.get(User, user_id)

    async def get_roles_by_user(self, user_id: str) -> list[Role]:
        ms = (await self.db.execute(select(Membership).where(Membership.user_id == user_id))).scalars().all()
        if not ms:
            return []
        role_ids = [m.role_id for m in ms]
        return list((await self.db.execute(select(Role).where(Role.id.in_(role_ids)))).scalars().all())

    async def save_refresh_token(self, user_id: str, token: str, ttl_days: int) -> None:
        await cache.set(f"aipostway:refresh:{user_id}", token, ttl=ttl_days * 86400)

    async def get_refresh_token(self, user_id: str) -> str | None:
        return await cache.get(f"aipostway:refresh:{user_id}")

    async def delete_refresh_token(self, user_id: str) -> None:
        await cache.delete(f"aipostway:refresh:{user_id}")

    async def invalidate_permission_cache(self, user_id: str) -> None:
        await cache.delete(f"aipostway:perm:{user_id}")

    async def get_permissions_snapshot(self, user_id: str) -> dict:
        raw = await cache.get(f"aipostway:perm:{user_id}")
        return json.loads(raw) if raw else {}
