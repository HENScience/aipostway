from __future__ import annotations

import json

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.gateway.repository import GatewayRepository
from app.gateway.schemas import CallLogOut, ChatRequest
from app.gateway.service import GatewayService
from app.models_config.repository import ModelsRepository
from app.shared.deps import Principal, require_permission

router = APIRouter(prefix="/gateway", tags=["模型网关"])


def _svc(db: AsyncSession) -> GatewayService:
    return GatewayService(GatewayRepository(db), ModelsRepository(db))


@router.post("/chat/completions")
async def chat_completions(
    body: ChatRequest,
    p: Principal = Depends(require_permission("gateway:call")),
    db: AsyncSession = Depends(get_db),
):
    svc = _svc(db)
    if body.stream:
        return StreamingResponse(
            svc.stream_chat(body, p),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    return await svc.chat(body, p)


@router.get("/logs", response_model=list[CallLogOut])
async def list_logs(
    limit: int = 50,
    model_name: str | None = None,
    p: Principal = Depends(require_permission("audit:read")),
    db: AsyncSession = Depends(get_db),
):
    rows = await GatewayRepository(db).list_logs(min(limit, 200), model_name)
    return [
        CallLogOut(
            id=r.id, request_id=r.request_id, model_name=r.model_name,
            prompt_tokens=r.prompt_tokens, completion_tokens=r.completion_tokens,
            total_tokens=r.total_tokens, cost_cny=r.cost_cny, latency_ms=r.latency_ms,
            status=r.status, error_code=r.error_code, created_at=r.created_at.isoformat(),
        )
        for r in rows
    ]
