from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.admin.repository import AdminRepository
from app.admin.schemas import ApiKeyCreate, GrantCreate, OrgCreate, RoleCreate, UserCreate
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.redis import cache
from app.core.security import generate_api_key, hash_password
from app.models import ApiKey, Membership, Organization, ResourceGrant, Role, User
from app.shared.deps import Principal

ADMIN_PERM = "admin:manage"
APIKEY_PERM = "apikey:manage"


class AdminService:
    def __init__(self, repo: AdminRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal, perm: str) -> None:
        if not principal.has(perm):
            raise ForbiddenError()

    async def create_org(self, body: OrgCreate, principal: Principal) -> Organization:
        self._check(principal, ADMIN_PERM)
        if await self.repo.get_org_by_code(body.code):
            raise ConflictError("组织编码已存在")
        org = Organization(name=body.name, code=body.code, token_quota_daily=body.token_quota_daily)
        await self.repo.save(org)
        return org

    async def list_orgs(self, principal: Principal) -> list[Organization]:
        self._check(principal, ADMIN_PERM)
        return await self.repo.list_orgs()

    async def create_user(self, body: UserCreate, principal: Principal) -> tuple[User, str]:
        self._check(principal, ADMIN_PERM)
        from sqlalchemy import select

        exists = (
            await self.repo.db.execute(select(User).where(User.email == body.email.lower()))
        ).scalar_one_or_none()
        if exists:
            raise ConflictError("该邮箱已注册")
        if not await self.repo.get_org(body.org_id):
            raise NotFoundError("组织不存在")
        role = await self.repo.get_role_by_code(body.role_code)
        if not role:
            raise NotFoundError("角色不存在")
        user = User(
            email=body.email.lower(),
            display_name=body.display_name,
            password_hash=hash_password(body.password),
        )
        self.repo.db.add(user)
        await self.repo.db.flush()
        self.repo.db.add(Membership(user_id=user.id, org_id=body.org_id, role_id=role.id))
        await self.repo.db.commit()
        await self.repo.db.refresh(user)
        return user, body.role_code

    async def list_users(self, principal: Principal) -> list[dict]:
        self._check(principal, ADMIN_PERM)
        return [
            {
                "id": u.id,
                "email": u.email,
                "display_name": u.display_name,
                "status": u.status,
                "org_id": (await self.repo.get_membership(u.id)).org_id
                if await self.repo.get_membership(u.id)
                else "",
                "role_code": role_code or "",
            }
            for u, role_code in await self.repo.list_users()
        ]

    async def create_role(self, body: RoleCreate, principal: Principal) -> Role:
        self._check(principal, ADMIN_PERM)
        if await self.repo.get_role_by_code(body.code):
            raise ConflictError("角色编码已存在")
        role = Role(code=body.code, name=body.name, permissions=body.permissions, builtin=False)
        await self.repo.save(role)
        return role

    async def list_roles(self, principal: Principal) -> list[Role]:
        return await self.repo.list_roles()

    async def create_grant(self, body: GrantCreate, principal: Principal) -> ResourceGrant:
        self._check(principal, ADMIN_PERM)
        grant = ResourceGrant(
            org_id=principal.org_id,
            resource_type=body.resource_type,
            resource_id=body.resource_id,
            principal_type=body.principal_type,
            principal_id=body.principal_id,
            level=body.level,
        )
        await self.repo.save(grant)
        return grant

    async def list_grants(self, principal: Principal) -> list[ResourceGrant]:
        self._check(principal, "agent:read")
        return await self.repo.list_grants(None if principal.is_super_admin else principal.org_id)

    async def create_api_key(self, body: ApiKeyCreate, principal: Principal) -> ApiKey:
        self._check(principal, APIKEY_PERM)
        raw, prefix, key_hash = generate_api_key()
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)
            if body.expires_in_days
            else None
        )
        key = ApiKey(
            org_id=principal.org_id,
            name=body.name,
            key_hash=key_hash,
            prefix=prefix,
            scopes=body.scopes,
            quota_daily=body.quota_daily,
            expires_at=expires_at,
        )
        await self.repo.save(key)
        key.raw_key = raw  # type: ignore[attr-defined]
        return key

    async def list_api_keys(self, principal: Principal) -> list[ApiKey]:
        self._check(principal, APIKEY_PERM)
        return await self.repo.list_api_keys(principal.org_id)

    async def revoke_api_key(self, key_id: str, principal: Principal) -> None:
        self._check(principal, APIKEY_PERM)
        key = await self.repo.db.get(ApiKey, key_id)
        if not key:
            raise NotFoundError("API Key 不存在")
        key.status = "revoked"
        await self.repo.db.commit()
        await cache.delete(f"aipostway:apikey:rpm:{key.id}")
