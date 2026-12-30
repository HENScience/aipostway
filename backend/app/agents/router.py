from __future__ import annotations

import asyncio
import json
import re
import time

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.data_service import AgentDataService
from app.agents.repository import AgentsRepository
from app.agents.schemas import (
    AgentCreate, AgentOut, AgentResourceCreate, AgentUpdate,
    KnowledgeCreate, KnowledgeUpdate, SessionCreate, SessionUpdate, TaskCreate,
)
from app.agents.service import AgentsService
from app.audit.service import report_file_url, sanitize_report_markdown, sanitize_report_paths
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


def _report_url(task) -> str | None:
    return report_file_url(task.id) if task.output_doc_path else None


def _step_dict(s) -> dict:
    return {
        "id": s.id, "step_no": s.step_no, "phase": s.phase,
        "status": s.status, "round": s.round, "tool_name": s.tool_name,
        "title": sanitize_report_paths(_step_title(s.phase, s.action, s.title, s.tool_name)),
        "thought": sanitize_report_paths(s.thought),
        "action": sanitize_report_paths(s.action),
        "observation": sanitize_report_paths(s.observation),
        "tokens": s.tokens, "latency_ms": s.latency_ms,
    }


def _step_title(phase: str, action: str, title: str = "", tool_name: str = "") -> str:
    """优先使用执行时动态生成的标题，其次按真实工具名生成，避免固定阶段名带来的死板感。"""
    if title:
        return title
    if tool_name:
        return tool_name
    if phase in ("Tool", "Action"):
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
    rows = await _svc(db).list_resources(agent_id, p)
    return [AgentDataService._serialize_resource(r) if (r.meta_json or {}).get("format") else {
        "id": r.id, "agent_id": r.agent_id, "resource_type": r.resource_type,
        "name": r.name, "uri": r.uri, "rows": 0, "columns": 0, "fields": [],
        "format": "", "sheet": "", "numeric_stats": {}, "preview": "", "created_at": r.created_at.isoformat(),
    } for r in rows]


@router.post("/{agent_id}/resources/upload", status_code=201)
async def upload_resource(agent_id: str, file: UploadFile = File(...), p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).upload_resource(agent_id, file, p)


@router.delete("/{agent_id}/resources/{resource_id}", status_code=204)
async def delete_resource(agent_id: str, resource_id: str, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    await AgentDataService(db).delete_resource(agent_id, resource_id, p)


@router.get("/{agent_id}/knowledge")
async def list_knowledge(agent_id: str, p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).list_knowledge(agent_id, p)


@router.post("/{agent_id}/knowledge", status_code=201)
async def add_knowledge(agent_id: str, body: KnowledgeCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).add_manual_knowledge(agent_id, body.title, body.content, p)


@router.post("/{agent_id}/knowledge/upload", status_code=201)
async def upload_knowledge(agent_id: str, file: UploadFile = File(...), p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).upload_knowledge(agent_id, file, p)


@router.patch("/{agent_id}/knowledge/{item_id}")
async def update_knowledge(agent_id: str, item_id: str, body: KnowledgeUpdate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).update_knowledge(agent_id, item_id, body.title or "", body.content or "", p)


@router.delete("/{agent_id}/knowledge/{item_id}", status_code=204)
async def delete_knowledge(agent_id: str, item_id: str, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    await AgentDataService(db).delete_knowledge(agent_id, item_id, p)


@router.get("/{agent_id}/sessions")
async def list_sessions(
    agent_id: str,
    p: Principal = Depends(require_permission("agent:read")),
    db: AsyncSession = Depends(get_db),
):
    repo = AgentsRepository(db)
    sessions = await repo.list_sessions(
        agent_id,
        None if p.is_super_admin else p.org_id,
        None if p.is_super_admin else p.user_id,
    )
    result = []
    for s in sessions:
        tasks = await repo.list_session_tasks(s.id)
        result.append({
            "id": s.id,
            "agent_id": s.agent_id,
            "title": s.title,
            "summary_preview": (s.summary or "")[:120],
            "compressed_task_count": s.compressed_task_count,
            "title_auto_named": s.title_auto_named,
            "task_count": len(tasks),
            "last_active_at": s.last_active_at.isoformat(),
        })
    return result


@router.post("/{agent_id}/sessions", status_code=201)
async def create_session(
    agent_id: str,
    body: SessionCreate | None = None,
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    s = await _svc(db).create_session(agent_id, p, (body.title if body else "新建会话") or "新建会话")
    return {"id": s.id, "agent_id": s.agent_id, "title": s.title, "task_count": 0, "last_active_at": s.last_active_at.isoformat()}


@router.patch("/{agent_id}/sessions/{session_id}")
async def rename_session(
    agent_id: str,
    session_id: str,
    body: SessionUpdate,
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    s = await _svc(db).rename_session(agent_id, session_id, body.title, p)
    return {"id": s.id, "title": s.title}


@router.delete("/{agent_id}/sessions/{session_id}", status_code=204)
async def delete_session(
    agent_id: str,
    session_id: str,
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    await _svc(db).delete_session(agent_id, session_id, p)


@router.get("/{agent_id}/sessions/{session_id}/tasks")
async def list_session_tasks(
    agent_id: str,
    session_id: str,
    p: Principal = Depends(require_permission("agent:read")),
    db: AsyncSession = Depends(get_db),
):
    repo = AgentsRepository(db)
    session = await repo.get_session(session_id)
    if not session or session.agent_id != agent_id or session.is_deleted:
        raise NotFoundError("会话不存在")
    if not p.is_super_admin and (session.org_id != p.org_id or session.user_id != p.user_id):
        raise ForbiddenError("无权访问其他用户的会话")
    result = []
    for t in await repo.list_session_tasks(session_id):
        steps = await repo.list_steps(t.id)
        result.append({
            "id": t.id,
            "agent_id": t.agent_id,
            "session_id": t.session_id,
            "status": t.status,
            "input_text": t.input_text,
            "output_text": sanitize_report_markdown(t.output_text),
            "tokens": t.tokens,
            "latency_ms": t.latency_ms,
            "error_message": t.error_message,
            "retry_of_task_id": t.retry_of_task_id,
            "report_url": _report_url(t),
            "created_at": t.created_at.isoformat(),
            "steps": [_step_dict(s) for s in steps],
        })
    return result


@router.post("/tasks", status_code=202)
async def create_task(body: TaskCreate, p: Principal = Depends(require_permission("agent:run")), db: AsyncSession = Depends(get_db)):
    task = await _svc(db).create_task(
        body.agent_id, body.input_text, p, body.session_id, body.retry_of_task_id
    )
    return {
        "id": task.id,
        "status": task.status,
        "agent_id": task.agent_id,
        "session_id": task.session_id,
    }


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
        # 步骤在运行过程中会原地从 running 更新为 done/error，按内容签名推送增量更新
        seen: dict[str, tuple] = {}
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
                steps = await repo.list_steps(task_id)
                for step in steps:
                    signature = (
                        step.status, step.phase, step.round, step.tool_name, step.title,
                        step.thought, step.action, step.observation, step.tokens, step.latency_ms,
                    )
                    if seen.get(step.id) == signature:
                        continue
                    seen[step.id] = signature
                    yield f"event: step\ndata: {json.dumps(_step_dict(step), ensure_ascii=False)}\n\n"
                if current.status in ("succeeded", "failed"):
                    done = {
                        "status": current.status,
                        "output_text": sanitize_report_markdown(current.output_text),
                        "output_doc_path": current.output_doc_path,
                        "error_message": current.error_message,
                        "tokens": current.tokens,
                        "latency_ms": current.latency_ms,
                        "report_url": _report_url(current),
                        "steps": [_step_dict(s) for s in steps],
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
