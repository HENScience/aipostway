"""统一认证主体与权限依赖：支持 JWT 与 API Key 两种调用方式。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.errors import ForbiddenError, UnauthorizedError
from app.core.redis import cache
from app.core.security import decode_token, hash_api_key
from app.models import ApiKey, Membership, Role, User

BUILTIN_PERMISSIONS = {
    "super_admin": ["*"],
    "org_admin": [
        "model:read", "model:configure", "gateway:call", "agent:read", "agent:create",
        "agent:run", "audit:read", "stats:read", "capability:manage", "knowledge:manage",
        "admin:manage", "apikey:manage",
    ],
    "developer": [
        "model:read", "gateway:call", "agent:read", "agent:create", "agent:run",
        "audit:read", "stats:read", "capability:read", "knowledge:read", "apikey:manage",
    ],
    "analyst": [
        "model:read", "gateway:call", "agent:read", "agent:run",
        "audit:read", "stats:read", "capability:read", "knowledge:read",
    ],
    "viewer": ["model:read", "agent:read", "audit:read", "stats:read", "knowledge:read"],
}


@dataclass
class Principal:
    user_id: str | None
    org_id: str
    email: str
    display_name: str
    auth_type: str  # jwt | api_key
    api_key_id: str | None = None
    scopes: list[str] = field(default_factory=list)
    permissions: set[str] = field(default_factory=set)
    is_super_admin: bool = False

    def has(self, permission: str) -> bool:
        return self.is_super_admin or "*" in self.permissions or permission in self.permissions


async def resolve_principal(request: Request, db: AsyncSession) -> Principal:
    auth = request.headers.get("Authorization", "")
    api_key = request.headers.get("X-API-Key", "")

    if auth.startswith("Bearer "):
        payload = decode_token(auth[7:], "access")
        user_id = payload["sub"]
        user = await db.get(User, user_id)
        if not user or user.is_deleted or user.status != "active":
            raise UnauthorizedError()
        cache_key = f"aipostway:perm:{user_id}"
        cached = await cache.get(cache_key)
        if cached:
            import json

            data = json.loads(cached)
            perm_set = set(data["permissions"])
            org_id = data["org_id"]
            is_super = data["is_super_admin"]
        else:
            ms = (await db.execute(select(Membership).where(Membership.user_id == user_id))).scalars().all()
            role_ids = [m.role_id for m in ms]
            roles = (
                (await db.execute(select(Role).where(Role.id.in_(role_ids)))).scalars().all()
                if role_ids
                else []
            )
            perm_set = set()
            for role in roles:
                perm_set.update(role.permissions or [])
                if role.code == "super_admin":
                    perm_set.add("*")
            org_id = ms[0].org_id if ms else "default-org"
            is_super = any(r.code == "super_admin" for r in roles)
            import json

            await cache.set(
                cache_key,
                json.dumps(
                    {"permissions": sorted(perm_set), "org_id": org_id, "is_super_admin": is_super}
                ),
                ttl=300,
            )
        return Principal(
            user_id=user.id,
            org_id=org_id,
            email=user.email,
            display_name=user.display_name,
            auth_type="jwt",
            permissions=perm_set,
            is_super_admin=is_super,
        )

    if api_key:
        key_hash = hash_api_key(api_key)
        row = (
            await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash, ApiKey.is_deleted.is_(False)))
        ).scalar_one_or_none()
        if not row or row.status != "active":
            raise UnauthorizedError("API Key 无效或已吊销")
        if row.expires_at and row.expires_at.timestamp() < __import__("time").time():
            raise UnauthorizedError("API Key 已过期")
        await cache.sliding_window(f"aipostway:apikey:rpm:{row.id}", 600, 60)
        row.last_used_at = __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
        await db.commit()
        return Principal(
            user_id=None,
            org_id=row.org_id,
            email=f"apikey:{row.prefix}",
            display_name=row.name,
            auth_type="api_key",
            api_key_id=row.id,
            scopes=row.scopes or [],
            permissions=set(row.scopes or []),
            is_super_admin="*" in (row.scopes or []),
        )

    raise UnauthorizedError()


async def get_principal(request: Request, db: AsyncSession = Depends(get_db)) -> Principal:
    return await resolve_principal(request, db)


async def get_current_user(principal: Principal = Depends(get_principal)) -> Principal:
    if principal.auth_type != "jwt":
        raise UnauthorizedError("该操作需要用户登录")
    return principal


def require_permission(permission: str) -> Callable:
    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not principal.has(permission):
            raise ForbiddenError()
        return principal

    return _dep
