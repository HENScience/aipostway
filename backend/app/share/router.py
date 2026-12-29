"""公开只读报告分享：凭分享令牌免登录查看 Markdown 报告。"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import NotFoundError, ValidationError
from app.core.storage import MINIO_PREFIX, get_report_storage
from app.models import Agent, AgentTask, ReportShare

router = APIRouter(prefix="/share", tags=["报告分享"])


@router.get("/{token}")
async def get_shared_report(token: str, db: AsyncSession = Depends(get_db)):
    share = (
        await db.execute(
            select(ReportShare).where(
                ReportShare.token == token,
                ReportShare.is_deleted.is_(False),
                ReportShare.revoked.is_(False),
            )
        )
    ).scalar_one_or_none()
    if not share:
        raise NotFoundError("分享链接不存在或已撤销")
    expires_at = share.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at < datetime.now(timezone.utc):
        raise ValidationError("分享链接已过期")
    task = await db.get(AgentTask, share.task_id)
    if not task or not task.output_doc_path:
        raise NotFoundError("报告不存在")
    agent = await db.get(Agent, task.agent_id)
    stored = task.output_doc_path
    content: str | None = None
    if stored.startswith(MINIO_PREFIX):
        content = await get_report_storage().get_report(stored)
        if content is None:
            fallback = Path(get_settings().storage_dir) / "reports" / f"{task.id}.md"
            if fallback.exists():
                content = fallback.read_text(encoding="utf-8")
    else:
        path = Path(stored)
        if path.exists():
            content = path.read_text(encoding="utf-8")
    if content is None:
        raise NotFoundError("报告内容不可用")
    return {
        "task_id": task.id,
        "agent_name": agent.name if agent else "",
        "input_text": task.input_text,
        "markdown": content,
        "tokens": task.tokens,
        "created_at": task.created_at.isoformat(),
        "expires_at": expires_at.isoformat(),
    }
