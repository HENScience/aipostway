"""管理端只读查询：凭 X-Admin-Token 查看线索、订阅与访问统计。"""
from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models import Lead, PageView, Subscriber
from app.schemas import AdminStats, LeadOut

router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(x_admin_token: str = Header(default="")) -> None:
    expected = get_settings().admin_token
    if not expected or not secrets.compare_digest(x_admin_token or "", expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问")


@router.get("/leads", response_model=list[LeadOut], dependencies=[Depends(require_admin)])
async def list_leads(
    limit: int = 50,
    offset: int = 0,
    status_filter: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> list[Lead]:
    stmt = select(Lead).order_by(Lead.id.desc()).limit(min(max(limit, 1), 200)).offset(max(offset, 0))
    if status_filter:
        stmt = stmt.where(Lead.status == status_filter)
    return list((await db.execute(stmt)).scalars().all())


@router.get("/stats", response_model=AdminStats, dependencies=[Depends(require_admin)])
async def stats(db: AsyncSession = Depends(get_db)) -> AdminStats:
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=7)
    leads = (await db.execute(select(func.count(Lead.id)))).scalar_one()
    new_leads = (await db.execute(select(func.count(Lead.id)).where(Lead.status == "new"))).scalar_one()
    subscribers = (await db.execute(select(func.count(Subscriber.id)))).scalar_one()
    page_views = (await db.execute(select(func.count(PageView.id)))).scalar_one()
    page_views_7d = (await db.execute(select(func.count(PageView.id)).where(PageView.created_at >= since))).scalar_one()

    top_rows = await db.execute(
        select(PageView.path, func.count(PageView.id).label("views"))
        .group_by(PageView.path)
        .order_by(func.count(PageView.id).desc())
        .limit(8)
    )
    day_expr = func.date(PageView.created_at)
    lead_day_expr = func.date(Lead.created_at)
    lead_rows = await db.execute(
        select(lead_day_expr.label("day"), func.count(Lead.id).label("count"))
        .where(Lead.created_at >= since)
        .group_by(lead_day_expr)
        .order_by(lead_day_expr)
    )
    return AdminStats(
        leads=leads,
        new_leads=new_leads,
        subscribers=subscribers,
        page_views=page_views,
        page_views_7d=page_views_7d,
        top_pages=[{"path": r.path, "views": r.views} for r in top_rows],
        leads_7d=[{"day": str(r.day), "count": r.count} for r in lead_rows],
    )
