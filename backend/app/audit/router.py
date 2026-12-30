from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.repository import AuditRepository
from app.audit.service import AuditService, report_file_url, report_file_url_by_name
from app.core.database import get_db
from app.core.errors import ForbiddenError, NotFoundError
from app.core.security import decode_report_file_token, decode_report_link_token
from app.models import AgentTask, ReportShare
from app.shared.deps import Principal, require_permission, resolve_principal

router = APIRouter(prefix="/audit", tags=["审计"])


def _svc(db: AsyncSession) -> AuditService:
    return AuditService(AuditRepository(db))


async def _report_principal(
    request: Request,
    task_id: str,
    sig: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> Principal:
    """报告文件链接鉴权：支持短期任务签名（新标签页直接打开）或常规登录态。"""
    if sig:
        decode_report_link_token(sig, task_id)
        # 签名已绑定 task_id 且 2 小时过期，等价于该文件的一次性只读授权
        return Principal(
            user_id=None,
            org_id="default-org",
            email="report-link",
            display_name="report-link",
            auth_type="report_link",
            permissions={"audit:read"},
            is_super_admin=True,
        )
    principal = await resolve_principal(request, db)
    if not principal.has("audit:read"):
        raise ForbiddenError()
    return principal


async def _report_file_principal(
    request: Request,
    filename: str,
    sig: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> Principal:
    """按文件名访问报告：支持短期签名（工具输出链接新标签页打开）或常规登录态。"""
    if sig:
        decode_report_file_token(sig, filename)
        return Principal(
            user_id=None,
            org_id="default-org",
            email="report-link",
            display_name="report-link",
            auth_type="report_link",
            permissions={"audit:read"},
            is_super_admin=True,
        )
    principal = await resolve_principal(request, db)
    if not principal.has("audit:read"):
        raise ForbiddenError()
    return principal


@router.get("/reports/file-link/{filename}")
async def get_report_file_link(
    filename: str,
    p: Principal = Depends(require_permission("audit:read")),
):
    """生成按文件名访问的短期签名报告文件链接。"""
    return {"url": report_file_url_by_name(filename)}


@router.get("/reports/file/{filename}")
async def download_report_file(
    filename: str,
    inline: bool = False,
    sig: str | None = None,
    p: Principal = Depends(_report_file_principal),
    db: AsyncSession = Depends(get_db),
):
    """报告文件链接（工具输出中的历史报告）：默认下载附件，inline=true 浏览器内打开。"""
    name, content = await _svc(db).get_report_file(filename, p)
    disposition = "inline" if inline else "attachment"
    return PlainTextResponse(
        content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'{disposition}; filename="{name}"'},
    )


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


@router.get("/tasks/{task_id}/report-link")
async def get_report_link(
    task_id: str,
    p: Principal = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    """刷新报告文件链接（含短期签名），供浏览器新标签页打开或下载。"""
    task = await db.get(AgentTask, task_id)
    if not task or not task.output_doc_path:
        raise NotFoundError("该任务暂无报告文件")
    if not p.is_super_admin and task.org_id != p.org_id:
        raise ForbiddenError("无权访问其他组织的报告")
    url = report_file_url(task_id)
    return {"url": url, "inline_url": f"{url}&inline=1", "filename": f"{task_id}.md"}


@router.get("/tasks/{task_id}/report")
async def download_report(
    task_id: str,
    inline: bool = False,
    sig: str | None = None,
    p: Principal = Depends(_report_principal),
    db: AsyncSession = Depends(get_db),
):
    """报告文件链接：默认下载附件，inline=true 时在浏览器内直接打开。"""
    filename, content = await _svc(db).get_report(task_id, p)
    disposition = "inline" if inline else "attachment"
    return PlainTextResponse(
        content,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'{disposition}; filename="{filename}"'},
    )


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
