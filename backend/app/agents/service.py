from __future__ import annotations

import asyncio
import json
import time
import uuid
from pathlib import Path

from langgraph.errors import GraphRecursionError
from sqlalchemy import select

from app.agents.graph import _system_instruction, build_agent_graph
from app.agents.memory import auto_title_session, build_context_messages, ensure_session, touch_session
from app.agents.repository import AgentsRepository
from app.agents.tools import build_tool_registry
from app.audit.service import sanitize_report_markdown, strip_report_self_links
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.errors import ForbiddenError, NotFoundError, ValidationError
from app.core.logging import get_logger
from app.core.redis import STREAM_TASKS, cache
from app.core.storage import get_report_storage
from app.core.text_clean import sanitize_model_text
from app.gateway.repository import GatewayRepository
from app.gateway.service import GatewayService
from app.models import Agent, AgentResource, AgentStep, AgentTask, ModelCatalog
from app.models_config.repository import ModelsRepository
from app.shared.deps import Principal

logger = get_logger("aipostway.agents")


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
        task = AgentTask(
            org_id=principal.org_id,
            agent_id=agent_id,
            status="queued",
            input_text=input_text,
            created_by=principal.user_id,
            session_id=session.id,
            retry_of_task_id=retry_of_task_id,
        )
        await self.repo.save(task)
        payload = {"task_id": task.id, "org_id": principal.org_id}
        await cache.publish(STREAM_TASKS, payload)
        if get_settings().redis_memory:
            asyncio.create_task(execute_agent_task(task.id, principal))
        return task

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


async def execute_agent_task(task_id: str, principal: Principal | None = None) -> None:
    """幂等执行 Agent 任务：独立会话、逐步落盘、报告归档、失败记审计。"""
    lock = await cache.setnx(f"aipostway:task_lock:{task_id}", "1", ttl=3600)
    if not lock:
        return
    started = time.perf_counter()
    async with SessionLocal() as db:
        repo = AgentsRepository(db)
        task = await repo.get_task(task_id)
        if not task:
            return
        if task.status in ("succeeded", "failed", "running"):
            return
        agent = await repo.get_agent(task.agent_id)
        if not agent:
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
        task.status = "running"
        await db.commit()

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
            tool_schemas, tool_executors = await build_tool_registry(db, agent, resources, task.id)
            resource_dicts = [
                {"resource_type": r.resource_type, "name": r.name, "uri": r.uri, "meta_json": r.meta_json or {}}
                for r in resources
            ]
            system_prompt = _system_instruction({
                "system_prompt": agent.system_prompt,
                "tool_schemas": tool_schemas,
                "resources": resource_dicts,
            })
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
                db, session, task, gateway, eff_principal, agent.model_name, system_prompt
            )
            catalog_model = await gateway.models_service.repo.get_model_by_name(agent.model_name)
            state = {
                "input_text": task.input_text,
                "task_id": task.id,
                "system_prompt": agent.system_prompt,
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
            task.status = "succeeded"
            task.output_text = report
            task.output_doc_path = minio_path or str(doc_path)
            task.tokens = int(result["tokens"])
            task.latency_ms = int((time.perf_counter() - started) * 1000)
            await db.commit()
            await auto_title_session(
                db, session, task.input_text, report, gateway, eff_principal, agent.model_name
            )
            logger.info("agent_task_succeeded", extra={"event": "task_done", "task_id": task.id})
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
