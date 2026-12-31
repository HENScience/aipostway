from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.admin.repository import AdminRepository
from app.admin.schemas import (
    ApiKeyCreate, GrantCreate, GrantUpdate, OrgCreate, OrgUpdate,
    RoleCreate, RoleUpdate, UserCreate, UserUpdate,
)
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

    # ------------------------------------------------------------------ #
    # 编辑与删除：组织、用户、角色、资源授权
    # ------------------------------------------------------------------ #
    async def _get_org(self, org_id: str) -> Organization:
        org = await self.repo.get_org(org_id)
        if not org:
            raise NotFoundError("组织不存在")
        return org

    async def _get_role(self, role_id: str) -> Role:
        role = await self.repo.get_role(role_id)
        if not role or role.is_deleted:
            raise NotFoundError("角色不存在")
        return role

    async def _clear_role_perm_cache(self, role_id: str) -> None:
        from sqlalchemy import select

        members = (
            await self.repo.db.execute(
                select(Membership.user_id).where(Membership.role_id == role_id)
            )
        ).scalars().all()
        for uid in members:
            await cache.delete(f"aipostway:perm:{uid}")

    async def update_org(self, org_id: str, body: OrgUpdate, principal: Principal) -> Organization:
        self._check(principal, ADMIN_PERM)
        org = await self._get_org(org_id)
        data = body.model_dump(exclude_unset=True)
        if "code" in data and data["code"] != org.code:
            exists = await self.repo.get_org_by_code(data["code"])
            if exists and exists.id != org.id:
                raise ConflictError("组织编码已存在")
        for field, value in data.items():
            setattr(org, field, value)
        await self.repo.db.commit()
        await self.repo.db.refresh(org)
        return org

    async def delete_org(self, org_id: str, principal: Principal) -> None:
        self._check(principal, ADMIN_PERM)
        org = await self._get_org(org_id)
        if org.code == "default":
            raise ConflictError("默认企业组织不可删除")
        org.is_deleted = True
        org.status = "disabled"
        await self.repo.db.commit()

    async def update_user(self, user_id: str, body: UserUpdate, principal: Principal) -> dict:
        self._check(principal, ADMIN_PERM)
        from sqlalchemy import select

        user = await self.repo.db.get(User, user_id)
        if not user or user.is_deleted:
            raise NotFoundError("用户不存在")
        data = body.model_dump(exclude_unset=True)
        if "email" in data:
            email = data.pop("email").lower()
            exists = (
                await self.repo.db.execute(
                    select(User).where(User.email == email, User.id != user.id)
                )
            ).scalar_one_or_none()
            if exists:
                raise ConflictError("该邮箱已注册")
            user.email = email
        if "password" in data:
            user.password_hash = hash_password(data.pop("password"))
        role_code = data.pop("role_code", None)
        org_id = data.pop("org_id", None)
        for field, value in data.items():
            setattr(user, field, value)
        membership = await self.repo.get_membership(user.id)
        if org_id is not None or role_code is not None:
            target_org = org_id or (membership.org_id if membership else "")
            if not await self.repo.get_org(target_org):
                raise NotFoundError("组织不存在")
            new_role = None
            if role_code is not None:
                new_role = await self.repo.get_role_by_code(role_code)
                if not new_role:
                    raise NotFoundError("角色不存在")
            if membership:
                membership.org_id = target_org
                if new_role:
                    membership.role_id = new_role.id
            elif target_org and new_role:
                self.repo.db.add(Membership(user_id=user.id, org_id=target_org, role_id=new_role.id))
            else:
                raise ConflictError("用户缺少组织与角色归属")
        await self.repo.db.commit()
        await cache.delete(f"aipostway:perm:{user.id}")
        membership = await self.repo.get_membership(user.id)
        role = await self.repo.db.get(Role, membership.role_id) if membership else None
        return {
            "id": user.id, "email": user.email, "display_name": user.display_name,
            "status": user.status, "org_id": membership.org_id if membership else "",
            "role_code": role.code if role else "",
        }

    async def delete_user(self, user_id: str, principal: Principal) -> None:
        self._check(principal, ADMIN_PERM)
        if principal.user_id == user_id:
            raise ConflictError("不能删除当前登录账号")
        user = await self.repo.db.get(User, user_id)
        if not user or user.is_deleted:
            raise NotFoundError("用户不存在")
        user.is_deleted = True
        user.status = "disabled"
        membership = await self.repo.get_membership(user.id)
        if membership:
            membership.is_deleted = True
        await self.repo.db.commit()
        await cache.delete(f"aipostway:perm:{user.id}")

    async def update_role(self, role_id: str, body: RoleUpdate, principal: Principal) -> Role:
        self._check(principal, ADMIN_PERM)
        role = await self._get_role(role_id)
        data = body.model_dump(exclude_unset=True)
        for field, value in data.items():
            setattr(role, field, value)
        await self.repo.db.commit()
        await self.repo.db.refresh(role)
        await self._clear_role_perm_cache(role.id)
        return role

    async def delete_role(self, role_id: str, principal: Principal) -> None:
        self._check(principal, ADMIN_PERM)
        from sqlalchemy import select

        role = await self._get_role(role_id)
        if role.code == "super_admin":
            raise ConflictError("超级管理员角色不可删除")
        used = (
            await self.repo.db.execute(
                select(Membership.id).where(
                    Membership.role_id == role.id, Membership.is_deleted.is_(False)
                )
            )
        ).scalars().first()
        if used:
            raise ConflictError("该角色已分配给用户，请先修改用户角色后再删除")
        role.is_deleted = True
        await self.repo.db.commit()
        await self._clear_role_perm_cache(role.id)

    async def _get_grant(self, grant_id: str) -> ResourceGrant:
        grant = await self.repo.db.get(ResourceGrant, grant_id)
        if not grant or grant.is_deleted:
            raise NotFoundError("资源授权不存在")
        return grant

    async def update_grant(self, grant_id: str, body: GrantUpdate, principal: Principal) -> ResourceGrant:
        self._check(principal, ADMIN_PERM)
        grant = await self._get_grant(grant_id)
        data = body.model_dump(exclude_unset=True)
        for field, value in data.items():
            setattr(grant, field, value)
        await self.repo.db.commit()
        await self.repo.db.refresh(grant)
        return grant

    async def delete_grant(self, grant_id: str, principal: Principal) -> None:
        self._check(principal, ADMIN_PERM)
        grant = await self._get_grant(grant_id)
        grant.is_deleted = True
        await self.repo.db.commit()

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
