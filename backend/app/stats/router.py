from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.shared.deps import Principal, require_permission
from app.stats.repository import StatsRepository
from app.stats.service import StatsService

router = APIRouter(prefix="/stats", tags=["仪表盘统计"])


@router.get("/overview")
async def overview(p: Principal = Depends(require_permission("stats:read")), db: AsyncSession = Depends(get_db)):
    return await StatsService(StatsRepository(db)).overview(p)
