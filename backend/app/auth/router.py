from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.repository import AuthRepository
from app.auth.schemas import LoginRequest, MeResponse, TokenResponse
from app.auth.service import REFRESH_COOKIE, AuthService
from app.core.config import get_settings
from app.core.database import get_db
from app.shared.deps import Principal, get_current_user

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    service = AuthService(AuthRepository(db))
    tokens, refresh = await service.login(body)
    response.set_cookie(
        REFRESH_COOKIE,
        refresh,
        httponly=True,
        samesite="lax",
        secure=get_settings().env == "production",
        max_age=get_settings().refresh_token_ttl_days * 86400,
        path="/api/v1/auth",
    )
    return tokens


@router.post("/refresh", response_model=TokenResponse)
async def refresh(request: Request, db: AsyncSession = Depends(get_db)):
    service = AuthService(AuthRepository(db))
    return await service.refresh(request.cookies.get(REFRESH_COOKIE))


@router.post("/logout")
async def logout(
    response: Response,
    principal: Principal = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await AuthService(AuthRepository(db)).logout(principal)
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth")
    return {"message": "已退出登录"}


@router.get("/me", response_model=MeResponse)
async def me(principal: Principal = Depends(get_current_user)):
    return AuthService.me(principal)
