from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ApiKey, Membership, Organization, ResourceGrant, Role, User


class AdminRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_orgs(self) -> list[Organization]:
        return list((await self.db.execute(select(Organization).where(Organization.is_deleted.is_(False)))).scalars().all())

    async def get_org_by_code(self, code: str) -> Organization | None:
        return (await self.db.execute(select(Organization).where(Organization.code == code))).scalar_one_or_none()

    async def get_org(self, org_id: str) -> Organization | None:
        org = await self.db.get(Organization, org_id)
        return org if org and not org.is_deleted else None

    async def get_role_by_code(self, code: str) -> Role | None:
        return (
            await self.db.execute(
                select(Role).where(Role.code == code, Role.is_deleted.is_(False))
            )
        ).scalar_one_or_none()

    async def list_roles(self) -> list[Role]:
        return list((await self.db.execute(select(Role).where(Role.is_deleted.is_(False)))).scalars().all())

    async def get_role(self, role_id: str) -> Role | None:
        return await self.db.get(Role, role_id)

    async def list_users(self) -> list[tuple[User, str | None]]:
        users = (await self.db.execute(select(User).where(User.is_deleted.is_(False)))).scalars().all()
        out = []
        for u in users:
            m = (await self.db.execute(select(Membership).where(Membership.user_id == u.id))).scalars().first()
            role = await self.db.get(Role, m.role_id) if m else None
            out.append((u, role.code if role else None))
        return out

    async def get_membership(self, user_id: str) -> Membership | None:
        return (await self.db.execute(select(Membership).where(Membership.user_id == user_id))).scalars().first()

    async def list_grants(self, org_id: str | None = None) -> list[ResourceGrant]:
        stmt = select(ResourceGrant).where(ResourceGrant.is_deleted.is_(False))
        if org_id:
            stmt = stmt.where(ResourceGrant.org_id == org_id)
        return list((await self.db.execute(stmt)).scalars().all())

    async def list_api_keys(self, org_id: str) -> list[ApiKey]:
        return list(
            (await self.db.execute(select(ApiKey).where(ApiKey.org_id == org_id, ApiKey.is_deleted.is_(False))))
            .scalars()
            .all()
        )

    async def get_api_key_by_hash(self, key_hash: str) -> ApiKey | None:
        return (await self.db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))).scalar_one_or_none()

    async def save(self, obj) -> None:
        self.db.add(obj)
        await self.db.commit()
        await self.db.refresh(obj)
