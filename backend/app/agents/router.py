from __future__ import annotations

import asyncio
import json
import re
import time

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.chat_attachments import save_attachment
from app.agents.data_service import AgentDataService
from app.agents.repository import AgentsRepository
from app.agents.schemas import (
    AgentCreate, AgentOut, AgentResourceCreate, AgentUpdate, DataSourceConfig, DataSourceUpdate,
    FieldUpdateIn, HiveImportIn, KnowledgeCreate, KnowledgeUpdate, ResourcePreviewIn,
    ResourceSettingsUpdate, SessionCreate, SessionUpdate, TableLoadIn, TaskAppend, TaskCreate,
)
from app.agents.service import (
    AgentsService, finalize_cancelled_task, recover_task_if_stale, recover_stale_tasks,
)
from app.audit.service import report_file_url, sanitize_report_markdown, sanitize_report_paths
from app.core.database import SessionLocal, get_db
from app.core.errors import ForbiddenError, NotFoundError
from app.core.redis import append_task_instruction, cache, is_task_alive, request_task_cancel, task_cancel_key
from app.models import McpServer, Skill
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
    return [AgentDataService._serialize_resource(r) for r in rows]


@router.post("/{agent_id}/resources/upload", status_code=201)
async def upload_resource(agent_id: str, file: UploadFile = File(...), p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).upload_resource(agent_id, file, p)


@router.patch("/{agent_id}/resources/{resource_id}")
async def update_resource_settings(
    agent_id: str, resource_id: str, body: ResourceSettingsUpdate,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).update_resource_settings(agent_id, resource_id, body, p)


@router.patch("/{agent_id}/resources/{resource_id}/fields")
async def update_resource_fields(
    agent_id: str, resource_id: str, body: FieldUpdateIn,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).update_field_labels(agent_id, resource_id, body.fields, p)


@router.post("/{agent_id}/resources/{resource_id}/preview")
async def preview_resource(
    agent_id: str, resource_id: str, body: ResourcePreviewIn,
    p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).preview_resource(agent_id, resource_id, body, p)


@router.delete("/{agent_id}/resources/{resource_id}", status_code=204)
async def delete_resource(agent_id: str, resource_id: str, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    await AgentDataService(db).delete_resource(agent_id, resource_id, p)


# --------------------------------------------------------------------------- #
# 外部数据源：连接配置、库表浏览、表模型加载
# --------------------------------------------------------------------------- #
@router.get("/{agent_id}/data-sources")
async def list_data_sources(agent_id: str, p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).list_sources(agent_id, p)


@router.post("/{agent_id}/data-sources/upload", status_code=201)
async def upload_data_source(
    agent_id: str,
    file: UploadFile = File(...),
    name: str | None = None,
    p: Principal = Depends(require_permission("agent:create")),
    db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).create_file_source(agent_id, file, name, p)


@router.post("/{agent_id}/data-sources/test")
async def test_data_source(
    agent_id: str, body: DataSourceConfig,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).test_source_config(agent_id, body.model_dump(), p)


@router.post("/{agent_id}/data-sources", status_code=201)
async def create_data_source(
    agent_id: str, body: DataSourceConfig,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).create_source(agent_id, body.model_dump(), p)


@router.patch("/{agent_id}/data-sources/{source_id}")
async def update_data_source(
    agent_id: str, source_id: str, body: DataSourceUpdate,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).update_source(agent_id, source_id, body.model_dump(exclude_unset=True), p)


@router.delete("/{agent_id}/data-sources/{source_id}", status_code=204)
async def delete_data_source(
    agent_id: str, source_id: str,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    await AgentDataService(db).delete_source(agent_id, source_id, p)


@router.get("/{agent_id}/data-sources/{source_id}/tables")
async def browse_source_tables(
    agent_id: str, source_id: str, keyword: str = "", schema: str = "",
    page: int = 1, page_size: int = 10,
    p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).browse_tables(
        agent_id, source_id, keyword, schema, p, page=page, page_size=page_size
    )


@router.post("/{agent_id}/data-sources/{source_id}/tables/load")
async def load_source_tables(
    agent_id: str, source_id: str, body: TableLoadIn,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).load_tables(agent_id, source_id, body.tables, body.description, p)


# --------------------------------------------------------------------------- #
# Hive 数仓：仅支持离线迁移导入 ClickHouse（表清单、分区、导入任务）
# --------------------------------------------------------------------------- #
@router.get("/{agent_id}/data-sources/{source_id}/hive/tables")
async def browse_hive_tables(
    agent_id: str, source_id: str, keyword: str = "", schema: str = "",
    page: int = 1, page_size: int = 10,
    p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).browse_hive_tables(
        agent_id, source_id, keyword, schema, p, page=page, page_size=page_size
    )


@router.get("/{agent_id}/data-sources/{source_id}/hive/partitions")
async def hive_table_partitions(
    agent_id: str, source_id: str, table: str = "", schema: str = "",
    p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).hive_table_partitions(agent_id, source_id, schema, table, p)


@router.post("/{agent_id}/data-sources/{source_id}/hive/import", status_code=201)
async def create_hive_import(
    agent_id: str, source_id: str, body: HiveImportIn,
    p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).create_hive_import(
        agent_id, source_id, body.model_dump(by_alias=True), p
    )


@router.get("/{agent_id}/data-sources/{source_id}/hive/imports")
async def list_hive_imports(
    agent_id: str, source_id: str, limit: int = 20,
    p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).list_hive_imports(agent_id, source_id, p, limit=limit)


@router.get("/{agent_id}/knowledge")
async def list_knowledge(agent_id: str, p: Principal = Depends(require_permission("agent:read")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).list_knowledge(agent_id, p)


@router.post("/{agent_id}/knowledge", status_code=201)
async def add_knowledge(agent_id: str, body: KnowledgeCreate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).add_manual_knowledge(agent_id, body.title, body.content, p)


@router.post("/{agent_id}/knowledge/upload", status_code=201)
async def upload_knowledge(
    agent_id: str,
    file: UploadFile = File(...),
    knowledge_type: str = Form("business"),
    p: Principal = Depends(require_permission("agent:create")),
    db: AsyncSession = Depends(get_db),
):
    return await AgentDataService(db).upload_knowledge(agent_id, file, p, knowledge_type)


@router.patch("/{agent_id}/knowledge/{item_id}")
async def update_knowledge(agent_id: str, item_id: str, body: KnowledgeUpdate, p: Principal = Depends(require_permission("agent:create")), db: AsyncSession = Depends(get_db)):
    return await AgentDataService(db).update_knowledge(
        agent_id, item_id, body.title or "", body.content or "", p, body.knowledge_type
    )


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
        opts = t.options_json or {}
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
            "mcp_server_ids": list(opts.get("mcp_server_ids") or []),
            "mcp_servers": list(opts.get("mcp_servers") or []),
            "attachments": list(opts.get("attachments") or []),
            "skill_ids": list(opts.get("skill_ids") or []),
            "skills": list(opts.get("skills") or []),
            "report_url": _report_url(t),
            "created_at": t.created_at.isoformat(),
            "steps": [_step_dict(s) for s in steps],
        })
    return result


@router.get("/mcp-servers")
async def list_mcp_options(
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    """对话输入框可引用的 MCP Server 选项（按组织隔离，仅返回目录信息，不固化工具名）。"""
    rows = (
        await db.execute(select(McpServer).where(McpServer.is_deleted.is_(False)))
    ).scalars().all()
    visible = [
        s for s in rows if p.is_super_admin or s.org_id == p.org_id
    ]
    visible.sort(key=lambda s: (s.name or "").lower())
    return [
        {
            "id": s.id,
            "name": s.name,
            "transport": s.transport,
            "status": s.status,
            "tool_count": len(s.tools_json or []),
            "tools": [
                str(t.get("name")) for t in (s.tools_json or [])
                if isinstance(t, dict) and t.get("name")
            ][:40],
        }
        for s in visible
    ]


@router.get("/skills")
async def list_skill_options(
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    """对话输入框可引用的 Skill 选项（按组织隔离，仅返回已启用技能）。"""
    rows = (
        await db.execute(select(Skill).where(Skill.is_deleted.is_(False), Skill.status == "enabled"))
    ).scalars().all()
    visible = [s for s in rows if p.is_super_admin or s.org_id == p.org_id]
    visible.sort(key=lambda s: (s.name or "").lower())
    return [
        {
            "id": s.id,
            "name": s.name,
            "version": s.version,
            "description": s.description or "",
        }
        for s in visible
    ]


@router.post("/attachments", status_code=201)
async def upload_chat_attachment(
    file: UploadFile = File(...),
    p: Principal = Depends(require_permission("agent:run")),
):
    """上传对话附件：解析为上下文文本，返回附件元数据供创建任务时引用。"""
    return await save_attachment(file, p)


@router.post("/tasks", status_code=202)
async def create_task(body: TaskCreate, p: Principal = Depends(require_permission("agent:run")), db: AsyncSession = Depends(get_db)):
    task = await _svc(db).create_task(
        body.agent_id,
        body.input_text,
        p,
        body.session_id,
        body.retry_of_task_id,
        body.mcp_server_ids,
        body.attachments,
        body.skill_ids,
    )
    return {
        "id": task.id,
        "status": task.status,
        "agent_id": task.agent_id,
        "session_id": task.session_id,
    }


@router.post("/tasks/{task_id}/cancel", status_code=202)
async def cancel_task(
    task_id: str,
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    """手动暂停执行中的任务：worker 在下一个推理/工具边界安全收束并保留已完成轨迹。"""
    task = await AgentsRepository(db).get_task(task_id)
    if not task:
        raise NotFoundError("任务不存在")
    if not p.is_super_admin and (task.org_id != p.org_id or task.created_by != p.user_id):
        raise ForbiddenError("无权暂停其他用户的任务")
    if task.status in ("succeeded", "failed"):
        return {"task_id": task_id, "status": task.status, "cancelled": False}
    # 先写取消标记让存活 worker 在下一个推理/工具边界收束，同时立即落库保证暂停即时生效；
    # 若执行进程已失联（服务重启/崩溃），同样直接收束，避免任务永远停在执行中。
    alive = task.status == "running" and await is_task_alive(task_id)
    await request_task_cancel(task_id)
    if await finalize_cancelled_task(task_id, clear_cancel=not alive):
        return {"task_id": task_id, "status": "failed", "cancelled": True, "message": "任务已手动暂停"}
    await cache.delete(task_cancel_key(task_id))
    latest = await AgentsRepository(db).get_task(task_id)
    return {"task_id": task_id, "status": latest.status if latest else "failed", "cancelled": False}


@router.post("/tasks/{task_id}/append", status_code=202)
async def append_task(
    task_id: str,
    body: TaskAppend,
    p: Principal = Depends(require_permission("agent:run")),
    db: AsyncSession = Depends(get_db),
):
    """任务执行中追加新要求：worker 在下一轮推理前纳入模型上下文。"""
    task = await AgentsRepository(db).get_task(task_id)
    if not task:
        raise NotFoundError("任务不存在")
    if not p.is_super_admin and (task.org_id != p.org_id or task.created_by != p.user_id):
        raise ForbiddenError("无权修改其他用户的任务")
    if task.status in ("succeeded", "failed"):
        raise NotFoundError("任务已结束，无法追加要求，请发起新任务")
    if await recover_task_if_stale(task_id):
        raise NotFoundError("任务执行进程已中断，任务已终止，请重新发起")
    text = sanitize_report_markdown(body.instruction.strip()) or ""
    if not text:
        raise NotFoundError("追加内容不能为空")
    await append_task_instruction(task_id, text)
    return {"task_id": task_id, "appended": True}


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
                if current.status == "running" and not await is_task_alive(task_id):
                    # 执行进程失联（服务重启/崩溃）：立刻收束为失败再推送，避免前端一直转圈
                    if await recover_task_if_stale(task_id):
                        continue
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
