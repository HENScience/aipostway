from __future__ import annotations

import asyncio
import json
import os
import socket
import time
import uuid
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path

from langgraph.errors import GraphRecursionError
from sqlalchemy import select, update

from app.agents.chat_attachments import (
    build_attachments_context, format_skill_context, resolve_attachments,
)
from app.agents.graph import TaskCancelledError, _system_instruction, build_agent_graph
from app.agents.memory import auto_title_session, build_context_messages, ensure_session, touch_session
from app.agents.repository import AgentsRepository
from app.agents.tools import build_tool_registry
from app.audit.service import sanitize_report_markdown, strip_report_self_links
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.redis import (
    STREAM_TASKS, cache, clear_task_instructions, is_task_alive, is_task_cancelled,
    release_task_lease, task_cancel_key, task_lock_key, touch_task_heartbeat,
)
from app.core.storage import get_report_storage
from app.core.text_clean import sanitize_model_text
from app.gateway.repository import GatewayRepository
from app.gateway.service import GatewayService
from app.models import Agent, AgentResource, AgentStep, AgentTask, McpServer, ModelCatalog, Skill
from app.models_config.repository import ModelsRepository
from app.shared.deps import Principal

logger = get_logger("aipostway.agents")

# 任务执行租约：心跳周期刷新，进程崩溃后最多 TASK_HEARTBEAT_TTL 秒即可被判为失联并收束
TASK_HEARTBEAT_TTL = 30
TASK_HEARTBEAT_INTERVAL = 8
TASK_LOCK_TTL = 60
TASK_QUEUE_STALE_SECONDS = 600

PROCESS_ID = f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"

MSG_TASK_INTERRUPTED = "服务重启或执行进程异常中断，任务已终止，请点击重试"
MSG_TASK_CANCELLED = "任务已手动暂停"
MSG_QUEUE_TIMEOUT = "任务排队超时未被执行，请重新发起"


class AgentsService:
    def __init__(self, repo: AgentsRepository) -> None:
        self.repo = repo

    def _check(self, principal: Principal, perm: str) -> None:
        if not principal.has(perm):
            raise ForbiddenError()

    async def create_agent(self, body, principal: Principal) -> Agent:
        self._check(principal, "agent:create")
        if body.type == "general" and not principal.is_super_admin:
            self._check(principal, "admin:manage")
        model = (
            await self.repo.db.execute(
                select(ModelCatalog).where(
                    ModelCatalog.model_name == body.model_name,
                    ModelCatalog.enabled.is_(True),
                    ModelCatalog.is_deleted.is_(False),
                )
            )
        ).scalars().first()
        if not model:
            raise NotFoundError(f"模型 {body.model_name} 不存在或未启用，请先在模型配置中添加")
        agent = Agent(
            org_id=principal.org_id,
            type=body.type,
            name=body.name,
            description=body.description,
            model_name=body.model_name,
            system_prompt=body.system_prompt,
            tool_refs=body.tool_refs,
            config_json=body.config_json,
        )
        await self.repo.save(agent)
        return agent

    async def update_agent(self, agent_id: str, body, principal: Principal) -> Agent:
        self._check(principal, "agent:create")
        agent = await self.repo.get_agent(agent_id)
        if not agent:
            raise NotFoundError("Agent 不存在")
        if not principal.is_super_admin and agent.org_id != principal.org_id:
            raise ForbiddenError("无权修改其他组织的 Agent")
        data = body.model_dump(exclude_unset=True)
        if data.get("model_name"):
            model = (
                await self.repo.db.execute(
                    select(ModelCatalog).where(
                        ModelCatalog.model_name == data["model_name"],
                        ModelCatalog.enabled.is_(True),
                        ModelCatalog.is_deleted.is_(False),
                    )
                )
            ).scalars().first()
            if not model:
                raise NotFoundError(f"模型 {data['model_name']} 不存在或未启用，请先在模型配置中添加")
        if data.get("config_json") is not None:
            merged = dict(agent.config_json or {})
            merged.update(data["config_json"])
            if "max_steps" in merged:
                try:
                    steps = int(merged["max_steps"])
                except (TypeError, ValueError) as exc:
                    raise ValidationError("最大执行步骤数必须为整数") from exc
                if not 1 <= steps <= 64:
                    raise ValidationError("最大执行步骤数须在 1~64 之间")
                merged["max_steps"] = steps
            data["config_json"] = merged
        for field, value in data.items():
            if value is not None:
                setattr(agent, field, value)
        await self.repo.save(agent)
        return agent

    async def list_agents(self, principal: Principal, agent_type: str | None = None) -> list[Agent]:
        self._check(principal, "agent:read")
        return await self.repo.list_agents(
            None if principal.is_super_admin else principal.org_id, agent_type
        )

    async def add_resource(self, agent_id: str, body, principal: Principal) -> AgentResource:
        self._check(principal, "agent:create")
        if not await self.repo.get_agent(agent_id):
            raise NotFoundError("Agent 不存在")
        res = AgentResource(
            agent_id=agent_id,
            resource_type=body.resource_type,
            name=body.name,
            uri=body.uri,
            meta_json=body.meta_json,
        )
        await self.repo.save(res)
        return res

    async def list_resources(self, agent_id: str, principal: Principal) -> list[AgentResource]:
        self._check(principal, "agent:read")
        return await self.repo.get_resources(agent_id)

    async def create_task(
        self,
        agent_id: str,
        input_text: str,
        principal: Principal,
        session_id: str | None = None,
        retry_of_task_id: str | None = None,
        mcp_server_ids: list[str] | None = None,
        attachments: list[str] | None = None,
        skill_ids: list[str] | None = None,
    ) -> AgentTask:
        self._check(principal, "agent:run")
        agent = await self.repo.get_agent(agent_id)
        if not agent or agent.status != "active":
            raise NotFoundError("Agent 不存在或未启用")
        if not principal.is_super_admin and agent.org_id != principal.org_id:
            raise ForbiddenError("无权访问其他组织的 Agent")
        session = await ensure_session(self.repo.db, principal, agent_id, session_id)
        await touch_session(self.repo.db, session)
        if retry_of_task_id:
            original = await self.repo.get_task(retry_of_task_id)
            if not original or original.agent_id != agent_id or original.session_id != session.id:
                raise ValidationError("重试的原任务不存在或不属于当前会话")
            if original.status != "failed":
                raise ValidationError("仅支持从失败的任务进行重试")
        mcp_servers = await self._resolve_mcp_servers(mcp_server_ids or [], principal)
        attachment_meta = resolve_attachments(attachments or [], principal)
        skills = await self._resolve_skills(skill_ids or [], principal)
        task = AgentTask(
            org_id=principal.org_id,
            agent_id=agent_id,
            status="queued",
            input_text=input_text,
            created_by=principal.user_id,
            session_id=session.id,
            retry_of_task_id=retry_of_task_id,
            options_json={
                "mcp_server_ids": [s.id for s in mcp_servers],
                "mcp_servers": [s.name for s in mcp_servers],
                "attachment_ids": [a["id"] for a in attachment_meta],
                "attachments": attachment_meta,
                "skill_ids": [s.id for s in skills],
                "skills": [
                    {"id": s.id, "name": s.name, "version": s.version} for s in skills
                ],
            },
        )
        await self.repo.save(task)
        payload = {"task_id": task.id, "org_id": principal.org_id}
        await cache.publish(STREAM_TASKS, payload)
        if get_settings().redis_memory:
            asyncio.create_task(execute_agent_task(task.id, principal))
        return task

    async def _resolve_mcp_servers(self, mcp_server_ids: list[str], principal: Principal) -> list[McpServer]:
        """校验本轮输入框选中的 MCP Server 属于当前组织，去重并保持选择顺序。"""
        ids = list(dict.fromkeys(str(x).strip() for x in mcp_server_ids if str(x).strip()))
        if not ids:
            return []
        if len(ids) > 8:
            raise ValidationError("单次任务最多引用 8 个 MCP Server")
        rows = (
            await self.repo.db.execute(select(McpServer).where(McpServer.id.in_(ids)))
        ).scalars().all()
        allowed = [
            s for s in rows
            if not getattr(s, "is_deleted", False)
            and (principal.is_super_admin or s.org_id == principal.org_id)
        ]
        if len(allowed) != len(ids):
            raise ValidationError("所选 MCP Server 不存在或无权使用，请刷新后重试")
        order = {sid: idx for idx, sid in enumerate(ids)}
        return sorted(allowed, key=lambda s: order.get(s.id, len(order)))

    async def _resolve_skills(self, skill_ids: list[str], principal: Principal) -> list[Skill]:
        """校验本轮输入框选中的 Skill 属于当前组织且已启用，去重并保持选择顺序。"""
        ids = list(dict.fromkeys(str(x).strip() for x in skill_ids if str(x).strip()))
        if not ids:
            return []
        if len(ids) > 6:
            raise ValidationError("单次任务最多引用 6 个 Skill")
        rows = (
            await self.repo.db.execute(select(Skill).where(Skill.id.in_(ids)))
        ).scalars().all()
        allowed = [
            s for s in rows
            if not getattr(s, "is_deleted", False)
            and s.status == "enabled"
            and (principal.is_super_admin or s.org_id == principal.org_id)
        ]
        if len(allowed) != len(ids):
            raise ValidationError("所选 Skill 不存在、未启用或无权使用，请刷新后重试")
        order = {sid: idx for idx, sid in enumerate(ids)}
        return sorted(allowed, key=lambda s: order.get(s.id, len(order)))

    async def create_session(self, agent_id: str, principal: Principal, title: str = "新建会话"):
        self._check(principal, "agent:run")
        agent = await self.repo.get_agent(agent_id)
        if not agent:
            raise NotFoundError("Agent 不存在")
        if not principal.is_super_admin and agent.org_id != principal.org_id:
            raise ForbiddenError("无权访问其他组织的 Agent")
        return await ensure_session(self.repo.db, principal, agent_id, None)

    async def rename_session(self, agent_id: str, session_id: str, title: str, principal: Principal):
        self._check(principal, "agent:run")
        session = await self.repo.get_session(session_id)
        if not session or session.agent_id != agent_id or session.is_deleted:
            raise NotFoundError("会话不存在")
        if not principal.is_super_admin and (session.org_id != principal.org_id or session.user_id != principal.user_id):
            raise ForbiddenError("无权修改其他用户的会话")
        session.title = title.strip()[:128]
        await self.repo.db.commit()
        return session

    async def delete_session(self, agent_id: str, session_id: str, principal: Principal) -> None:
        self._check(principal, "agent:run")
        session = await self.repo.get_session(session_id)
        if not session or session.agent_id != agent_id or session.is_deleted:
            raise NotFoundError("会话不存在")
        if not principal.is_super_admin and (session.org_id != principal.org_id or session.user_id != principal.user_id):
            raise ForbiddenError("无权删除其他用户的会话")
        session.is_deleted = True
        await self.repo.db.commit()


async def _heartbeat_loop(task_id: str, owner: str) -> None:
    """执行中定期续约，进程存活心跳即存在；进程崩溃后心跳自动过期。"""
    while True:
        await asyncio.sleep(TASK_HEARTBEAT_INTERVAL)
        try:
            await touch_task_heartbeat(task_id, owner, ttl=TASK_HEARTBEAT_TTL)
        except Exception:
            logger.warning("task_heartbeat_failed", extra={"event": "heartbeat_error", "task_id": task_id})


async def _close_task(
    task_id: str,
    status: str,
    message: str,
    *,
    latency_ms: int | None = None,
    clear_steps: bool = True,
) -> bool:
    """条件收束任务状态（仅当仍处于 queued/running 时生效），并标记未完成步骤、清理租约键。"""
    async with SessionLocal() as db:
        values: dict = {"status": status, "error_message": message, "updated_at": datetime.now(timezone.utc)}
        if latency_ms is not None:
            values["latency_ms"] = latency_ms
        res = await db.execute(
            update(AgentTask)
            .where(AgentTask.id == task_id, AgentTask.status.in_(("queued", "running")))
            .values(**values)
        )
        if not res.rowcount:
            await db.rollback()
            return False
        if clear_steps:
            await db.execute(
                update(AgentStep)
                .where(AgentStep.task_id == task_id, AgentStep.status == "running")
                .values(status="error", updated_at=datetime.now(timezone.utc))
            )
        await db.commit()
    await clear_task_instructions(task_id)
    return True


async def finalize_cancelled_task(task_id: str, *, clear_cancel: bool = True) -> bool:
    """将任务落库为手动暂停：无论执行进程是否存活，暂停指令都立即生效。

    clear_cancel=False 用于执行进程仍存活时，保留取消标记供 worker 在下一个步骤边界安全收束。
    """
    async with SessionLocal() as db:
        task = await db.get(AgentTask, task_id)
        if not task:
            return False
        latency = int(max(0.0, (datetime.now(timezone.utc) - task.created_at).total_seconds()) * 1000)
    ok = await _close_task(task_id, "failed", MSG_TASK_CANCELLED, latency_ms=latency)
    if clear_cancel:
        await cache.delete(task_cancel_key(task_id))
    if ok:
        logger.info("agent_task_cancelled", extra={"event": "task_cancelled", "task_id": task_id})
    return ok


async def recover_stale_tasks() -> int:
    """巡检并收束孤儿任务：运行中但心跳失联，或排队超时未执行。"""
    try:
        async with SessionLocal() as db:
            rows = (
                await db.execute(
                    select(AgentTask.id, AgentTask.status, AgentTask.created_at).where(
                        AgentTask.status.in_(("queued", "running"))
                    )
                )
            ).all()
        now = datetime.now(timezone.utc)
        recovered = 0
        for task_id, status, created_at in rows:
            if await is_task_alive(task_id):
                continue
            if status == "running":
                if await _close_task(task_id, "failed", MSG_TASK_INTERRUPTED):
                    recovered += 1
                    logger.warning("agent_task_interrupted", extra={"event": "task_recovered", "task_id": task_id})
                continue
            age = (now - created_at).total_seconds() if created_at else 0
            if age > TASK_QUEUE_STALE_SECONDS:
                if await _close_task(task_id, "failed", MSG_QUEUE_TIMEOUT):
                    recovered += 1
                    logger.warning("agent_task_queue_timeout", extra={"event": "task_recovered", "task_id": task_id})
        return recovered
    except Exception:
        logger.exception("task_recovery_failed", extra={"event": "task_recovery_error"})
        return 0


async def recover_task_if_stale(task_id: str) -> bool:
    """单个任务失联检查（SSE 轮询中使用，收束后前端可立即收到结束事件）。"""
    if not task_id or await is_task_alive(task_id):
        return False
    async with SessionLocal() as db:
        task = await db.get(AgentTask, task_id)
        if not task or task.status not in ("running", "queued"):
            return False
        if task.status == "queued":
            age = (datetime.now(timezone.utc) - task.created_at).total_seconds()
            if age <= TASK_QUEUE_STALE_SECONDS:
                return False
            message = MSG_QUEUE_TIMEOUT
        else:
            message = MSG_TASK_INTERRUPTED
        latency = int(max(0.0, (datetime.now(timezone.utc) - task.created_at).total_seconds()) * 1000)
    ok = await _close_task(task_id, "failed", message, latency_ms=latency)
    if ok:
        await cache.delete(task_cancel_key(task_id))
        logger.warning("agent_task_interrupted_inline", extra={"event": "task_recovered", "task_id": task_id})
    return ok


async def execute_agent_task(task_id: str, principal: Principal | None = None) -> None:
    """幂等执行 Agent 任务：独立会话、逐步落盘、报告归档、失败记审计。"""
    owner = f"{PROCESS_ID}:{uuid.uuid4().hex[:8]}"
    lock = await cache.setnx(task_lock_key(task_id), owner, ttl=TASK_LOCK_TTL)
    if not lock:
        return
    started = time.perf_counter()
    heartbeat_task: asyncio.Task | None = None
    async with SessionLocal() as db:
        repo = AgentsRepository(db)
        task = await repo.get_task(task_id)
        if not task:
            await release_task_lease(task_id, owner)
            return
        if task.status in ("succeeded", "failed", "running"):
            await release_task_lease(task_id, owner)
            return
        if await is_task_cancelled(task_id):
            task.status = "failed"
            task.error_message = MSG_TASK_CANCELLED
            task.latency_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
            await release_task_lease(task_id, owner)
            await cache.delete(task_cancel_key(task_id))
            return
        agent = await repo.get_agent(task.agent_id)
        if not agent:
            await release_task_lease(task_id, owner)
            return
        resources = await repo.get_resources(agent.id)
        gateway = GatewayService(GatewayRepository(db), ModelsRepository(db))
        eff_principal = principal or Principal(
            user_id=task.created_by,
            org_id=task.org_id,
            email="worker@aipostway.local",
            display_name="任务执行器",
            auth_type="jwt",
            permissions={"gateway:call", "agent:run"},
            is_super_admin=True,
        )
        await touch_task_heartbeat(task_id, owner, ttl=TASK_HEARTBEAT_TTL)
        heartbeat_task = asyncio.create_task(_heartbeat_loop(task_id, owner))
        res = await db.execute(
            update(AgentTask)
            .where(AgentTask.id == task_id, AgentTask.status == "queued")
            .values(status="running", updated_at=datetime.now(timezone.utc))
        )
        if not res.rowcount:
            # 已被暂停/收束，放弃执行，避免状态被重新激活
            await db.rollback()
            heartbeat_task.cancel()
            with suppress(asyncio.CancelledError):
                await heartbeat_task
            heartbeat_task = None
            await release_task_lease(task_id, owner)
            await cache.delete(task_cancel_key(task_id))
            return
        await db.commit()
        await db.refresh(task)

        async def on_step(
            step_no: int, phase: str, thought: str, action: str, observation: str,
            tokens: int, latency_ms: int, *,
            step_id: str | None = None, status: str = "done",
            round: int = 0, tool_name: str = "", title: str = "",
        ) -> str:
            """实时落盘执行轨迹：进行中先创建 running 记录，完成后原地更新，SSE 增量推送。"""
            if step_id:
                row = await repo.db.get(AgentStep, step_id)
                if row:
                    row.phase = phase
                    row.status = status
                    row.round = round
                    if tool_name:
                        row.tool_name = tool_name
                    if title:
                        row.title = title
                    if thought:
                        row.thought = thought
                    if action:
                        row.action = action
                    if observation:
                        row.observation = observation
                    if tokens:
                        row.tokens = tokens
                    if latency_ms:
                        row.latency_ms = latency_ms
                    await repo.db.commit()
                    return row.id
            step = AgentStep(
                task_id=task.id,
                step_no=step_no,
                phase=phase,
                status=status,
                round=round,
                tool_name=tool_name,
                title=title,
                thought=thought,
                action=action,
                observation=observation,
                tokens=tokens,
                latency_ms=latency_ms,
            )
            await repo.append_step(step)
            return step.id

        try:
            options = dict(task.options_json or {})
            mcp_ids = [str(x) for x in (options.get("mcp_server_ids") or [])]
            tool_schemas, tool_executors = await build_tool_registry(
                db, agent, resources, task.id, mcp_server_ids=mcp_ids
            )
            effective_mcp_tools = sorted(n for n in tool_executors if n.startswith("mcp__"))
            if mcp_ids:
                options["mcp_tools"] = effective_mcp_tools
                task.options_json = options
                await db.commit()
            resource_dicts = [
                {"resource_type": r.resource_type, "name": r.name, "uri": r.uri, "meta_json": r.meta_json or {}}
                for r in resources
            ]
            # 输入框附件：解析后的资料仅拼入本次提问，不写入会话历史与任务原始输入
            attachment_ids = [str(a.get("id") if isinstance(a, dict) else a) for a in (options.get("attachment_ids") or [])]
            attachment_context = build_attachments_context(task.org_id, attachment_ids)
            current_input = task.input_text
            if attachment_context:
                current_input = f"{task.input_text}\n\n{attachment_context}"
            # 输入框临时引用的 Skill：规范拼入本轮系统提示
            skill_ids = [str(x) for x in (options.get("skill_ids") or []) if str(x)]
            selected_skills: list[Skill] = []
            if skill_ids:
                skill_rows = (
                    await db.execute(select(Skill).where(Skill.id.in_(skill_ids)))
                ).scalars().all()
                allowed_skills = [
                    s for s in skill_rows
                    if not getattr(s, "is_deleted", False)
                    and s.status == "enabled"
                    and (eff_principal.is_super_admin or s.org_id == eff_principal.org_id)
                ]
                order = {sid: idx for idx, sid in enumerate(skill_ids)}
                selected_skills = sorted(allowed_skills, key=lambda s: order.get(s.id, len(order)))
            skill_context = format_skill_context(selected_skills)
            base_prompt = agent.system_prompt or ""
            if skill_context:
                base_prompt = f"{base_prompt}\n\n{skill_context}".strip()
            system_prompt = _system_instruction({
                "system_prompt": base_prompt,
                "tool_schemas": tool_schemas,
                "resources": resource_dicts,
            })
            # Agent 知识库：报告模板全量作为写作规范，业务知识按用户问题语义相似度检索注入
            from app.agents.knowledge_index import build_knowledge_context
            knowledge_context = await build_knowledge_context(db, agent.id, task.input_text)
            if knowledge_context:
                system_prompt = f"{system_prompt}\n\n{knowledge_context}"
            session = await repo.get_session(task.session_id) if task.session_id else None
            if not session:
                from app.models import AgentSession
                session = AgentSession(
                    org_id=task.org_id,
                    agent_id=agent.id,
                    user_id=task.created_by or "",
                    title="新建会话",
                    summary="",
                    compressed_task_count=0,
                    title_auto_named=False,
                    created_by=task.created_by,
                )
                db.add(session)
                await db.commit()
                await db.refresh(session)
                task.session_id = session.id
                await db.commit()
            context_messages = await build_context_messages(
                db, session, task, gateway, eff_principal, agent.model_name, system_prompt,
                current_input=current_input,
            )
            catalog_model = await gateway.models_service.repo.get_model_by_name(agent.model_name)
            state = {
                "input_text": current_input,
                "task_id": task.id,
                "system_prompt": base_prompt,
                "model_name": agent.model_name,
                "max_output_tokens": catalog_model.max_output_tokens if catalog_model else None,
                "tool_refs": agent.tool_refs or [],
                "resources": resource_dicts,
                "step_no": 0,
                "max_steps": int(agent.config_json.get("max_steps", get_settings().agent_max_steps)),
                "rounds": 0,
                "messages": context_messages,
                "tool_schemas": tool_schemas,
                "tool_executors": tool_executors,
                "report": "",
                "tokens": 0,
                "last_tool_calls": [],
                "has_tool_calls": False,
                "need_correction": False,
                "principal": eff_principal,
                "gateway": gateway,
                "on_step": on_step,
            }
            # 每轮推理 = reason_step + tool_step 两个图节点；按 Agent 最大执行步骤数放宽递归上限
            recursion_limit = max(50, (int(state["max_steps"]) + 3) * 2 + 10)
            result = await build_agent_graph().ainvoke(
                state, config={"recursion_limit": recursion_limit}
            )
            report = strip_report_self_links(
                sanitize_report_markdown(sanitize_model_text(result["report"]))
            ) or ""
            storage = Path(get_settings().storage_dir) / "reports"
            storage.mkdir(parents=True, exist_ok=True)
            doc_path = storage / f"{task.id}.md"
            doc_text = (
                f"# {agent.name} 分析报告\n\n"
                f"- 任务 ID：{task.id}\n- 输入：{task.input_text}\n- 模型：{agent.model_name}\n"
                f"- 工具调用轮次：{result['rounds']}\n\n"
                f"## 报告正文\n\n{report}\n"
            )
            doc_path.write_text(doc_text, encoding="utf-8")
            minio_path = await get_report_storage().put_report(task.id, doc_text)
            done = await db.execute(
                update(AgentTask)
                .where(AgentTask.id == task.id, AgentTask.status == "running")
                .values(
                    status="succeeded",
                    output_text=report,
                    output_doc_path=minio_path or str(doc_path),
                    tokens=int(result["tokens"]),
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    updated_at=datetime.now(timezone.utc),
                )
            )
            if not done.rowcount:
                # 执行期间已被暂停收束：不覆盖暂停结果
                await db.rollback()
                logger.info("agent_task_result_discarded", extra={"event": "task_cancelled", "task_id": task.id})
                return
            await db.commit()
            await auto_title_session(
                db, session, task.input_text, report, gateway, eff_principal, agent.model_name
            )
            logger.info("agent_task_succeeded", extra={"event": "task_done", "task_id": task.id})
        except TaskCancelledError:
            task.status = "failed"
            task.error_message = MSG_TASK_CANCELLED
            task.latency_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
            logger.info("agent_task_cancelled", extra={"event": "task_cancelled", "task_id": task.id})
        except GraphRecursionError as exc:
            task.status = "failed"
            task.error_message = "任务推理轮次超出图递归上限，请调大 Agent「最大执行步骤数」或简化问题后重试"
            task.latency_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
            logger.warning("agent_task_recursion_limit", extra={"event": "task_failed", "task_id": task.id, "error": str(exc)[:300]})
        except Exception as exc:
            task.status = "failed"
            task.error_message = str(exc)[:500]
            task.latency_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
            logger.exception("agent_task_failed", extra={"event": "task_failed", "task_id": task.id})
        finally:
            if heartbeat_task:
                heartbeat_task.cancel()
                with suppress(asyncio.CancelledError):
                    await heartbeat_task
            await release_task_lease(task_id, owner)
            await cache.delete(task_cancel_key(task_id))
            await clear_task_instructions(task_id)
