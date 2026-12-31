"""公开接口：健康检查、方案、预约线索、订阅、访问埋点。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Lead, PageView, Plan, Subscriber
from app.ratelimit import client_ip, limiter
from app.schemas import (
    LeadCreate,
    LeadCreated,
    PlanOut,
    SubscribeIn,
    SubscribeOut,
    TrackIn,
)

router = APIRouter()


def _guard(request: Request) -> None:
    if not limiter.allow(client_ip(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="提交过于频繁，请稍后再试",
        )


@router.get("/health")
async def health(db: AsyncSession = Depends(get_db)) -> dict:
    db_ok = True
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "service": "aipostway-site", "db": "ok" if db_ok else "error"}


@router.get("/plans", response_model=list[PlanOut])
async def list_plans(db: AsyncSession = Depends(get_db)) -> list[Plan]:
    rows = await db.execute(select(Plan).where(Plan.active.is_(True)).order_by(Plan.sort_order))
    return list(rows.scalars().all())


@router.post("/leads", response_model=LeadCreated, status_code=status.HTTP_201_CREATED)
async def create_lead(payload: LeadCreate, request: Request, db: AsyncSession = Depends(get_db)) -> LeadCreated:
    _guard(request)
    lead = Lead(
        name=payload.name,
        email=str(payload.email).lower(),
        company=payload.company,
        role=payload.role,
        phone=payload.phone,
        plan=payload.plan,
        message=payload.message,
        source_page=payload.source_page,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent", "")[:255],
    )
    db.add(lead)
    await db.commit()
    await db.refresh(lead)
    return LeadCreated(id=lead.id, message="预约已收到，我们会在 1 个工作日内与你联系。")


@router.post("/subscribe", response_model=SubscribeOut, status_code=status.HTTP_201_CREATED)
async def subscribe(payload: SubscribeIn, request: Request, db: AsyncSession = Depends(get_db)) -> SubscribeOut:
    _guard(request)
    email = str(payload.email).lower()
    existing = (await db.execute(select(Subscriber).where(Subscriber.email == email))).scalars().first()
    if existing:
        return SubscribeOut(subscribed=True, message="你已订阅，最新动态会第一时间发送到该邮箱。")
    db.add(Subscriber(email=email))
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
    return SubscribeOut(subscribed=True, message="订阅成功，产品动态与版本发布将发送到你的邮箱。")


@router.post("/track", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def track(payload: TrackIn, request: Request, db: AsyncSession = Depends(get_db)) -> Response:
    _guard(request)
    page = payload.path.split("?")[0][:128] or "/"
    db.add(PageView(path=page, referrer=payload.referrer[:255]))
    try:
        await db.commit()
    except Exception:
        await db.rollback()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
