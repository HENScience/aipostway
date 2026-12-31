"""Agent 长短期记忆：短期为当前会话历史问答，长期为压缩摘要。

关键约束：历史任务中模型调用工具产生的 tool / tool_calls 消息绝不回灌给模型；
只有本次任务执行期间真实产生的工具结果参与当前推理循环，避免 Token 迅速超限。
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import get_logger
from app.gateway.schemas import ChatRequest
from app.gateway.service import GatewayService, estimate_tokens
from app.models import AgentSession, AgentTask, ModelCatalog
from app.shared.deps import Principal

logger = get_logger("aipostway.agents.memory")

DEFAULT_TITLE = "新建会话"
MAX_SUMMARY_CHARS = 4000
RECENT_PAIR_KEEP = 2
MAX_RECENT_PAIRS = 6


def _clip(text: str | None, limit: int) -> str:
    value = (text or "").strip()
    return value if len(value) <= limit else value[:limit] + "…"


def _qa_pairs(tasks: list[AgentTask]) -> list[dict]:
    """仅提取历史问答文本，不包含任何 tool / tool_calls 消息。"""
    messages: list[dict] = []
    for t in tasks:
        messages.append({"role": "user", "content": _clip(t.input_text, 1200)})
        messages.append({"role": "assistant", "content": _clip(t.output_text, 1600)})
    return messages


async def _context_budget(db: AsyncSession, model_name: str) -> int:
    row = (
        await db.execute(
            select(ModelCatalog.context_length).where(ModelCatalog.model_name == model_name)
        )
    ).scalars().first()
    ctx = int(row or get_settings().default_context_length)
    return min(max(2500, int(ctx * 0.3)), 6000)


async def _compress(
    gateway: GatewayService,
    principal: Principal,
    model_name: str,
    old_summary: str,
    tasks: list[AgentTask],
) -> str | None:
    """将较早的历史问答压缩为长期记忆摘要，摘要只含问答结论，不含工具输出。"""
    lines = [f"Q：{_clip(t.input_text, 600)}\nA：{_clip(t.output_text, 800)}" for t in tasks]
    body = "\n\n".join(lines)
    if old_summary:
        body = f"已有会话摘要：\n{_clip(old_summary, 2400)}\n\n新增历史问答：\n{body}"
    system = (
        "你是企业 Agent 的会话记忆压缩器。请把历史问答压缩为一段简洁的中文摘要"
        "（不超过 1200 字），保留用户目标、关键结论、重要数据与后续依赖的上下文；"
        "不要包含工具调用原始输出，不要编造内容，只输出摘要正文。"
    )
    try:
        resp = await gateway.chat(
            ChatRequest(
                model=model_name,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": body}],
                temperature=0.1,
                max_tokens=1200,
            ),
            principal,
        )
        content = (resp["choices"][0]["message"].get("content") or "").strip()
        return content[:MAX_SUMMARY_CHARS] or None
    except Exception:
        logger.warning("session_compress_failed", extra={"event": "memory_compress_failed", "model": model_name})
        return None


async def ensure_session(
    db: AsyncSession,
    principal: Principal,
    agent_id: str,
    session_id: str | None = None,
) -> AgentSession:
    """获取或创建会话；新建会话默认命名为「新建会话」。"""
    session: AgentSession | None = None
    if session_id:
        session = await db.get(AgentSession, session_id)
        if session:
            if not principal.is_super_admin and (session.org_id != principal.org_id or session.user_id != principal.user_id):
                from app.core.errors import ForbiddenError
                raise ForbiddenError("无权访问其他用户的会话")
            return session
        if len(session_id) > 36:
            session_id = None  # 兼容旧版超长 session_id，重新创建标准 UUID 会话

    now = datetime.now(timezone.utc)
    session = AgentSession(
        org_id=principal.org_id,
        agent_id=agent_id,
        user_id=principal.user_id,
        title=DEFAULT_TITLE,
        summary="",
        compressed_task_count=0,
        title_auto_named=False,
        last_active_at=now,
        created_by=principal.user_id,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def touch_session(db: AsyncSession, session: AgentSession) -> None:
    session.last_active_at = datetime.now(timezone.utc)
    await db.commit()


async def _retry_cutoff(db: AsyncSession, task: AgentTask) -> datetime | None:
    """沿 retry_of_task_id 链回溯到最初的失败任务，返回其创建时间作为上下文截止时间。"""
    current_id = task.retry_of_task_id
    seen: set[str] = {task.id}
    for _ in range(16):
        if not current_id or current_id in seen:
            return None
        seen.add(current_id)
        original = await db.get(AgentTask, current_id)
        if not original:
            return None
        if original.retry_of_task_id:
            current_id = original.retry_of_task_id
        else:
            return original.created_at
    return None


async def build_context_messages(
    db: AsyncSession,
    session: AgentSession,
    task: AgentTask,
    gateway: GatewayService,
    principal: Principal,
    model_name: str,
    system_prompt: str,
    current_input: str | None = None,
) -> list[dict]:
    """构造模型输入：系统提示 + 长期摘要 + 短期历史问答 + 本次问题。

    历史工具结果一律不进入返回的消息列表；本次执行时由 graph.tool_node 追加真实工具消息。
    current_input 允许在本次问题后附带输入框上传的附件资料，不写入会话历史。
    """
    stmt = select(AgentTask).where(
        AgentTask.session_id == session.id,
        AgentTask.id != task.id,
        AgentTask.status == "succeeded",
        AgentTask.output_text.is_not(None),
    )
    cutoff = await _retry_cutoff(db, task)
    if cutoff is not None:
        # 从中间失败任务重试时，只沿用失败之前的历史问答，避免把后续轮次当作前置上下文
        stmt = stmt.where(AgentTask.created_at < cutoff)
    history = list(
        (await db.execute(stmt.order_by(AgentTask.created_at, AgentTask.id))).scalars().all()
    )
    compressed = min(max(int(session.compressed_task_count or 0), 0), len(history))
    recent = history[compressed:]
    budget = await _context_budget(db, model_name)

    # 超过预算时压缩较早的问答对为长期摘要，始终保留最近两轮原文作为短期记忆
    if len(recent) > RECENT_PAIR_KEEP and estimate_tokens(_qa_pairs(recent)) > budget:
        cut = len(recent) - RECENT_PAIR_KEEP
        to_compress = recent[:cut]
        summary = await _compress(gateway, principal, model_name, session.summary or "", to_compress)
        if summary:
            session.summary = summary
            session.compressed_task_count = compressed + cut
        else:
            # 压缩失败时仅跳过更早的原文，避免 Token 超限（已有摘要仍保留）
            session.compressed_task_count = compressed + cut
        await db.commit()
        recent = recent[cut:]

    if len(recent) > MAX_RECENT_PAIRS:
        skipped = recent[:-MAX_RECENT_PAIRS]
        session.compressed_task_count = compressed + len(skipped)
        await db.commit()
        recent = recent[-MAX_RECENT_PAIRS:]

    qa_messages = _qa_pairs(recent)
    while qa_messages and estimate_tokens(qa_messages) > budget:
        qa_messages = qa_messages[2:]

    system = system_prompt
    if session.summary:
        system += "\n\n## 历史会话摘要（长期记忆，仅含已确认的问答结论）\n" + session.summary
    return [{"role": "system", "content": system}] + qa_messages + [{
        "role": "user",
        "content": current_input if current_input is not None else task.input_text,
    }]


async def auto_title_session(
    db: AsyncSession,
    session: AgentSession,
    question: str,
    answer: str,
    gateway: GatewayService,
    principal: Principal,
    model_name: str,
) -> None:
    """模型回答结束后，依据问答内容自动总结并重命名默认会话。"""
    if session.title != DEFAULT_TITLE and session.title_auto_named:
        return
    system = (
        "请为下面的一问一答生成会话标题，不超过 18 个汉字，准确概括用户意图与结论，"
        "只输出标题文本，不要引号、编号或额外说明。"
    )
    body = f"用户问题：{_clip(question, 600)}\n模型回答：{_clip(answer, 900)}"
    title = " ".join(_clip(question, 24).split()) or DEFAULT_TITLE
    try:
        resp = await gateway.chat(
            ChatRequest(
                model=model_name,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": body}],
                temperature=0.2,
                max_tokens=64,
            ),
            principal,
        )
        generated = (resp["choices"][0]["message"].get("content") or "").strip()
        generated = generated.strip("\"'“”《》 ").splitlines()[0].strip() if generated else ""
        if generated:
            title = generated[:48]
    except Exception:
        logger.warning("session_auto_title_failed", extra={"event": "session_title_failed", "session_id": session.id})
    session.title = title
    session.title_auto_named = True
    session.last_active_at = datetime.now(timezone.utc)
    await db.commit()
