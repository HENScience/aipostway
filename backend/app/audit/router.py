from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.repository import AuditRepository
from app.audit.service import AuditService
from app.core.database import get_db
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/audit", tags=["审计"])


def _svc(db: AsyncSession) -> AuditService:
    return AuditService(AuditRepository(db))


@router.get("/tasks")
async def list_tasks(
    status: str | None = None,
    limit: int = 50,
    agent_id: str | None = None,
    session_id: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    p: Principal = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _svc(db).list_tasks(
        p, status, limit, agent_id, session_id, created_from, created_to
    )


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).get_task(task_id, p)


@router.get("/tasks/{task_id}/report")
async def download_report(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    filename, content = await _svc(db).get_report(task_id, p)
    return PlainTextResponse(content, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})
