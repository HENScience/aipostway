from __future__ import annotations

from datetime import datetime, timezone

from app.auth.repository import AuthRepository
from app.auth.schemas import LoginRequest, TokenResponse
from app.core.config import get_settings
from app.core.errors import UnauthorizedError
from app.core.logging import get_logger
from app.core.security import (
    REFRESH_TOKEN_TYPE,
    create_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models import Membership, Organization, Role, User
from app.shared.deps import BUILTIN_PERMISSIONS, Principal

logger = get_logger("aipostway.auth")
REFRESH_COOKIE = "aipostway_refresh"
BUILTIN_ROLE_NAMES = {
    "super_admin": "超级管理员",
    "org_admin": "组织管理员",
    "developer": "开发者",
    "analyst": "分析师",
    "viewer": "只读访客",
}


class AuthService:
    def __init__(self, repo: AuthRepository) -> None:
        self.repo = repo
        self.settings = get_settings()

    async def ensure_builtin_roles(self) -> None:
        """幂等补齐内置角色，保证已有管理员的旧部署也具备完整角色列表。"""
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError

        db = self.repo.db
        existing = set((await db.execute(select(Role.code))).scalars().all())
        missing = [code for code in BUILTIN_PERMISSIONS if code not in existing]
        if not missing:
            return
        for code in missing:
            db.add(
                Role(
                    code=code,
                    name=BUILTIN_ROLE_NAMES.get(code, code),
                    permissions=BUILTIN_PERMISSIONS[code],
                    builtin=True,
                )
            )
        try:
            await db.commit()
            logger.info("builtin_roles_ensured", extra={"event": "builtin_roles", "codes": missing})
        except IntegrityError:
            # 多实例并发启动时由另一方完成初始化
            await db.rollback()

    async def bootstrap_admin(self) -> None:
        await self.ensure_builtin_roles()
        email = self.settings.bootstrap_admin_email.lower()
        if await self.repo.get_user_by_email(email):
            return
        from sqlalchemy import select
        from sqlalchemy.exc import IntegrityError

        db = self.repo.db
        try:
            org = (await db.execute(select(Organization).where(Organization.code == "default"))).scalar_one_or_none()
            if not org:
                org = Organization(name="默认企业组织", code="default")
                db.add(org)
            role = (await db.execute(select(Role).where(Role.code == "super_admin"))).scalar_one_or_none()
            if not role:
                role = Role(
                    code="super_admin",
                    name="超级管理员",
                    permissions=BUILTIN_PERMISSIONS["super_admin"],
                    builtin=True,
                )
                db.add(role)
            user = User(
                email=email,
                display_name="系统管理员",
                password_hash=hash_password(self.settings.bootstrap_admin_password),
            )
            db.add(user)
            await db.flush()
            db.add(Membership(user_id=user.id, org_id=org.id, role_id=role.id))
            await db.commit()
        except IntegrityError:
            # 多 worker 进程同时启动时由另一个进程完成初始化，避免启动失败
            await db.rollback()
            logger.info("bootstrap_admin_concurrent", extra={"event": "bootstrap_admin"})
            return
        logger.info("bootstrap_admin_created", extra={"event": "bootstrap_admin"})

    async def login(self, body: LoginRequest) -> tuple[TokenResponse, str]:
        user = await self.repo.get_user_by_email(body.email)
        if not user or not verify_password(body.password, user.password_hash):
            raise UnauthorizedError("邮箱或密码错误")
        if user.status != "active":
            raise UnauthorizedError("账号已停用")
        access, exp = create_token(user.id, "access")
        refresh, _ = create_token(user.id, REFRESH_TOKEN_TYPE)
        await self.repo.save_refresh_token(user.id, refresh, self.settings.refresh_token_ttl_days)
        return (
            TokenResponse(
                access_token=access,
                expires_in=self.settings.access_token_ttl_minutes * 60,
            ),
            refresh,
        )

    async def refresh(self, refresh_token: str | None) -> TokenResponse:
        if not refresh_token:
            raise UnauthorizedError("缺少刷新令牌")
        payload = decode_token(refresh_token, REFRESH_TOKEN_TYPE)
        user_id = payload["sub"]
        stored = await self.repo.get_refresh_token(user_id)
        if stored != refresh_token:
            raise UnauthorizedError("刷新令牌已失效")
        access, exp = create_token(user_id, "access")
        return TokenResponse(access_token=access, expires_in=self.settings.access_token_ttl_minutes * 60)

    async def logout(self, principal: Principal) -> None:
        if principal.user_id:
            await self.repo.delete_refresh_token(principal.user_id)
            await self.repo.invalidate_permission_cache(principal.user_id)

    @staticmethod
    def me(principal: Principal) -> dict:
        return {
            "id": principal.user_id,
            "email": principal.email,
            "display_name": principal.display_name,
            "org_id": principal.org_id,
            "permissions": sorted(principal.permissions),
            "is_super_admin": principal.is_super_admin,
        }
