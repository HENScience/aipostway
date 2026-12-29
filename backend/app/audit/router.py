from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.repository import AuditRepository
from app.audit.service import AuditService
from app.core.database import get_db
from app.core.errors import ForbiddenError, NotFoundError
from app.models import AgentTask, ReportShare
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
    keyword: str | None = None,
    p: Principal = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _svc(db).list_tasks(
        p, status, limit, agent_id, session_id, created_from, created_to, keyword
    )


# 注意：静态路径必须注册在 /tasks/{task_id} 之前，避免被当作任务 ID
@router.get("/tasks/paged")
async def list_tasks_paged(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    status: str | None = None,
    agent_id: str | None = None,
    session_id: str | None = None,
    created_from: str | None = None,
    created_to: str | None = None,
    keyword: str | None = None,
    p: Principal = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _svc(db).list_tasks_paged(
        p, page, page_size, status, agent_id, session_id, created_from, created_to, keyword
    )


@router.get("/tasks/{task_id}")
async def get_task(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).get_task(task_id, p)


@router.get("/tasks/{task_id}/report")
async def download_report(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    filename, content = await _svc(db).get_report(task_id, p)
    return PlainTextResponse(content, media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.post("/tasks/{task_id}/share")
async def create_share(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    task = await db.get(AgentTask, task_id)
    if not task:
        raise NotFoundError("任务不存在")
    if not p.is_super_admin and task.org_id != p.org_id:
        raise ForbiddenError("无权分享其他组织的报告")
    if not task.output_doc_path:
        raise NotFoundError("该任务暂无报告文件")
    now = datetime.now(timezone.utc)
    active = (
        await db.execute(
            select(ReportShare).where(
                ReportShare.task_id == task_id,
                ReportShare.revoked.is_(False),
                ReportShare.is_deleted.is_(False),
                ReportShare.expires_at > now,
            )
        )
    ).scalars().first()
    if active:
        token = active.token
        expires_at = active.expires_at
    else:
        token = secrets.token_urlsafe(18)
        expires_at = now + timedelta(days=7)
        db.add(ReportShare(
            task_id=task_id,
            token=token,
            created_by=p.user_id,
            expires_at=expires_at,
        ))
        await db.commit()
    return {"token": token, "url": f"/share/{token}", "expires_at": expires_at.isoformat()}


@router.delete("/tasks/{task_id}/share", status_code=204)
async def revoke_share(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    task = await db.get(AgentTask, task_id)
    if not task:
        raise NotFoundError("任务不存在")
    if not p.is_super_admin and task.org_id != p.org_id:
        raise ForbiddenError("无权撤销其他组织的分享")
    rows = (await db.execute(select(ReportShare).where(ReportShare.task_id == task_id))).scalars().all()
    for row in rows:
        row.revoked = True
    await db.commit()


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: str, p: Principal = Depends(require_permission("audit:read")), db: AsyncSession = Depends(get_db)):
    await _svc(db).delete_task(task_id, p)
    return {"message": "任务已删除"}
