"""LangGraph 状态机：规划 → 工具调用 → 反思 → 报告，逐步写入审计轨迹。"""
from __future__ import annotations

import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph


class AgentState(TypedDict):
    input_text: str
    system_prompt: str
    model_name: str
    tool_refs: list[str]
    resources: list[dict]
    step_no: int
    max_steps: int
    observations: list[str]
    plan: str
    report: str
    tokens: int
    need_more: bool
    principal: Any
    gateway: Any
    on_step: Any


async def _llm(state: AgentState, system: str, user: str) -> tuple[str, int]:
    from app.gateway.schemas import ChatRequest

    body = ChatRequest(
        model=state["model_name"],
        messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        temperature=0.3,
        max_tokens=2048,
    )
    resp = await state["gateway"].chat(body, state["principal"])
    content = resp["choices"][0]["message"]["content"]
    tokens = int(resp.get("usage", {}).get("total_tokens", 0))
    return content, tokens


async def _record(state: AgentState, phase: str, thought: str, action: str, observation: str, tokens: int, latency_ms: int) -> None:
    state["step_no"] += 1
    state["tokens"] += tokens
    await state["on_step"](state["step_no"], phase, thought, action, observation, tokens, latency_ms)


async def plan_node(state: AgentState) -> AgentState:
    started = time.perf_counter()
    system = state["system_prompt"] or "你是企业智能分析助手，先制定清晰的执行计划。"
    user = f"请针对以下目标制定分步执行计划，并说明需要调用的数据或工具：\n{state['input_text']}"
    text, tokens = await _llm(state, system, user)
    state["plan"] = text
    await _record(state, "Plan", "解析用户目标并拆解子任务", "llm.plan", text[:2000], tokens, int((time.perf_counter() - started) * 1000))
    return state


async def tool_node(state: AgentState) -> AgentState:
    started = time.perf_counter()
    idx = len(state["observations"])
    tool_refs = state["tool_refs"]
    resources = state["resources"]
    if tool_refs:
        tool = tool_refs[idx % len(tool_refs)]
        action = f"tool.invoke:{tool}"
    elif resources:
        res = resources[idx % len(resources)]
        action = f"data.{res['resource_type']}:{res['name']}"
    else:
        action = "llm.analyze" if idx % 2 == 0 else "mcp:enterprise.data_query"

    system = state["system_prompt"] or "你是企业智能分析助手。"
    context = "; ".join(state["observations"][-3:])
    user = (
        f"目标：{state['input_text']}\n计划：{state['plan'][:800]}\n"
        f"当前执行动作：{action}\n已有观察：{context}\n"
        "请给出本轮的结构化观察结论与关键指标，不要编造无法验证的数据。"
    )
    text, tokens = await _llm(state, system, user)
    state["observations"].append(text)
    await _record(state, "Tool", f"选择 {action} 获取证据", action, text[:2000], tokens, int((time.perf_counter() - started) * 1000))
    return state


async def reflect_node(state: AgentState) -> AgentState:
    started = time.perf_counter()
    system = "你是质量控制节点，判断当前证据是否足以生成最终报告，只回答 READY 或 CONTINUE 及简短理由。"
    user = f"目标：{state['input_text']}\n观察摘要：{' | '.join(state['observations'])[:1500]}"
    text, tokens = await _llm(state, system, user)
    # 至少完成 2 轮工具/思考，达到上限或判定 READY 后进入报告阶段
    state["need_more"] = len(state["observations"]) < 2 and state["step_no"] < state["max_steps"]
    if "CONTINUE" in text.upper():
        state["need_more"] = state["need_more"] or len(state["observations"]) < 3
    await _record(state, "Reflect", "评估证据充分性", "llm.reflect", text[:1000], tokens, int((time.perf_counter() - started) * 1000))
    return state


async def report_node(state: AgentState) -> AgentState:
    started = time.perf_counter()
    system = "你是企业报告撰写专家，输出结构化 Markdown 报告，包含概述、关键发现、风险与建议。"
    user = (
        f"目标：{state['input_text']}\n执行计划：{state['plan'][:800]}\n"
        f"观察记录：\n" + "\n".join(f"- {o[:500]}" for o in state["observations"]) +
        "\n请生成完整分析报告。"
    )
    text, tokens = await _llm(state, system, user)
    state["report"] = text
    await _record(state, "Report", "汇总证据并生成结果文档", "report.write", text[:2000], tokens, int((time.perf_counter() - started) * 1000))
    return state


def route_after_reflect(state: AgentState) -> str:
    return "tool_step" if state["need_more"] else "report_step"


def build_agent_graph():
    graph = StateGraph(AgentState)
    # 节点名不得与 AgentState 键名冲突（plan/report 是状态字段）
    graph.add_node("plan_step", plan_node)
    graph.add_node("tool_step", tool_node)
    graph.add_node("reflect_step", reflect_node)
    graph.add_node("report_step", report_node)
    graph.set_entry_point("plan_step")
    graph.add_edge("plan_step", "tool_step")
    graph.add_edge("tool_step", "reflect_step")
    graph.add_conditional_edges(
        "reflect_step", route_after_reflect, {"tool_step": "tool_step", "report_step": "report_step"}
    )
    graph.add_edge("report_step", END)
    return graph.compile()
