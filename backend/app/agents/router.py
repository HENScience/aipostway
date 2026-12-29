from __future__ import annotations

import asyncio
import json
import re
import time

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.repository import AgentsRepository
from app.agents.schemas import AgentCreate, AgentOut, AgentResourceCreate, AgentUpdate, TaskCreate
from app.agents.service import AgentsService
from app.core.database import SessionLocal, get_db
from app.core.errors import ForbiddenError, NotFoundError
from app.shared.deps import Principal, require_permission

PHASE_TITLES = {
    "Think": "Thinking",
    "Tool": "调用工具",
    "Report": "最终答复",
    "Plan": "制定执行计划",
    "Reflect": "反思与证据校验",
}


def _step_title(phase: str, action: str) -> str:
    """工具步骤直接以真实工具名作为标题，避免固定阶段名带来的死板感。"""
    if phase == "Tool":
        match = re.match(r"^([A-Za-z0-9_]+)", action or "")
        if match:
            return match.group(1)
    return PHASE_TITLES.get(phase, phase)

router = APIRouter(prefix="/agents", tags=["Agents"])


def _svc(db: AsyncSession) -> AgentsService:
    return AgentsService(AgentsRepository(db))


@router.get("", response_model=list[AgentOut])
async def list_agents(
    type: str | None = None,
    p: Principal = Depends(require_permission("agent:read")),
    db: AsyncSession = Depends(get_db),
):
    return await _svc(db).list_agents(p, type)


@router.post("", response_model=AgentOut, status_code=201)
async def create_agent(body: AgentCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).create_agent(body, p)


@router.patch("/{agent_id}", response_model=AgentOut)
async def update_agent(agent_id: str, body: AgentUpdate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).update_agent(agent_id, body, p)


@router.post("/{agent_id}/resources", status_code=201)
async def add_resource(agent_id: str, body: AgentResourceCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    res = await _svc(db).add_resource(agent_id, body, p)
    return {"id": res.id, "resource_type": res.resource_type, "name": res.name, "uri": res.uri}


@router.get("/{agent_id}/resources")
async def list_resources(agent_id: str, p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await _svc(db).list_resources(agent_id, p)


@router.post("/tasks", status_code=202)
async def create_task(body: TaskCreate, p: Principal = Depends(require_permission("agent:run")), db: AsyncSession = Depends(get_db)):
    task = await _svc(db).create_task(body.agent_id, body.input_text, p, body.session_id)
    return {"id": task.id, "status": task.status, "agent_id": task.agent_id, "session_id": task.session_id}


@router.get("/tasks/{task_id}/stream")
async def stream_task(
    task_id: str,
    p: Principal = Depends(require_permission("agent:read")),
    db: AsyncSession = Depends(get_db),
):
    """以 SSE 增量推送 Agent 任务阶段、推理内容与工具调用结果。

    直接读取数据库增量，兼容本地内存模式与 Docker 独立 worker 进程，不丢事件。
    """
    task = await AgentsRepository(db).get_task(task_id)
    if not task:
        raise NotFoundError("任务不存在")
    if not p.is_super_admin and task.org_id != p.org_id:
        raise ForbiddenError("无权访问其他组织的任务")

    async def event_generator():
        seen: set[str] = set()
        last_status: str | None = None
        started = time.monotonic()
        last_beat = started
        while True:
            async with SessionLocal() as session:
                repo = AgentsRepository(session)
                current = await repo.get_task(task_id)
                if not current:
                    yield f"event: error\ndata: {json.dumps({'message': '任务不存在'}, ensure_ascii=False)}\n\n"
                    return
                if current.status != last_status:
                    last_status = current.status
                    yield f"event: status\ndata: {json.dumps({'status': current.status}, ensure_ascii=False)}\n\n"
                for step in await repo.list_steps(task_id):
                    if step.id in seen:
                        continue
                    seen.add(step.id)
                    payload = {
                        "id": step.id,
                        "step_no": step.step_no,
                        "phase": step.phase,
                        "title": _step_title(step.phase, step.action),
                        "thought": step.thought,
                        "action": step.action,
                        "observation": step.observation,
                        "tokens": step.tokens,
                        "latency_ms": step.latency_ms,
                    }
                    yield f"event: step\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                if current.status in ("succeeded", "failed"):
                    done = {
                        "status": current.status,
                        "output_text": current.output_text,
                        "output_doc_path": current.output_doc_path,
                        "error_message": current.error_message,
                        "tokens": current.tokens,
                        "latency_ms": current.latency_ms,
                        "report_storage": "minio" if (current.output_doc_path or "").startswith("minio://") else "local",
                    }
                    yield f"event: done\ndata: {json.dumps(done, ensure_ascii=False)}\n\n"
                    return
            now = time.monotonic()
            if now - started > 600:
                yield "event: timeout\ndata: {}\n\n"
                return
            if now - last_beat > 20:
                last_beat = now
                yield ": keepalive\n\n"
            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
