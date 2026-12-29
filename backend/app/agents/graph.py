"""Claude Code 式自主 Agent 循环：模型推理(Function Calling) ↔ 真实工具执行。

不预设固定阶段与步骤数量：由模型自主决定何时思考、调用哪些工具、调用几轮，
直到模型不再请求工具即输出最终答复；所有推理与真实工具输出逐步写入审计轨迹与 SSE。
"""
from __future__ import annotations

import json
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents.tools import execute_tool_call
from app.gateway.schemas import ChatRequest


class AgentState(TypedDict):
    input_text: str
    task_id: str
    system_prompt: str
    model_name: str
    max_output_tokens: int | None
    tool_refs: list[str]
    resources: list[dict]
    step_no: int
    max_steps: int
    rounds: int
    messages: list[dict]
    tool_schemas: list[dict]
    tool_executors: dict[str, Any]
    report: str
    tokens: int
    last_tool_calls: list[dict]
    has_tool_calls: bool
    principal: Any
    gateway: Any
    on_step: Any


def _system_instruction(state: AgentState) -> str:
    base = state["system_prompt"] or "你是企业智能分析助手，基于可验证的工具结果给出结论。"
    tools = ", ".join(s["function"]["name"] for s in state["tool_schemas"])
    parts = [
        base,
        "你可以自主决定直接回答或调用工具；涉及数值计算、数据分析、文件与网络事实时，必须调用工具获取真实结果，禁止编造工具输出。",
        f"可用工具：{tools or '（无）'}",
        "工作风格参考 Claude Code：简短说明当前意图，逐步调用工具，基于真实结果给出清晰、结构化的最终答复（Markdown）。",
    ]
    if state["resources"]:
        res = []
        for r in state["resources"]:
            meta = r.get("meta_json") or {}
            detail = ""
            if meta.get("rows") is not None:
                detail = f"，{meta['rows']} 行 × {meta.get('columns', 0)} 列，字段 {meta.get('fields', [])}"
            res.append(f"{r['name']}({r['resource_type']}:{r['uri']}{detail})")
        parts.append(
            "已授权数据资源：" + "; ".join(res)
            + "；读取时先用 list_files 查看路径，再用 read_file / analyze_text 分析真实数据。"
        )
    return "\n".join(parts)


async def _record(
    state: AgentState, phase: str, thought: str, action: str,
    observation: str, tokens: int, latency_ms: int,
) -> None:
    state["step_no"] += 1
    state["tokens"] += tokens
    await state["on_step"](
        state["step_no"], phase,
        thought[:6000], action[:6000], observation[:12000], tokens, latency_ms,
    )


async def reason_node(state: AgentState) -> AgentState:
    """模型自主思考并决定是否发起工具调用；无工具调用时输出即最终答复。"""
    started = time.perf_counter()
    # 严格隔离：仅投递本次任务执行期间产生的 tool 消息，历史工具输出绝不回灌模型
    current_task = state.get("task_id", "")
    messages = [
        {k: v for k, v in m.items() if k != "_task_id"}
        for m in state["messages"]
        if m.get("role") != "tool" or m.get("_task_id") == current_task
    ]
    resp = await state["gateway"].chat_with_tools(
        ChatRequest(model=state["model_name"], messages=messages, temperature=0.3, max_tokens=state.get("max_output_tokens")),
        state["principal"],
        state["tool_schemas"],
    )
    content = resp.get("content") or ""
    calls = resp.get("tool_calls") or []
    tokens = int(resp.get("usage", {}).get("total_tokens", 0))
    state["rounds"] += 1
    state["last_tool_calls"] = calls
    state["messages"] = state["messages"] + [{
        "role": "assistant",
        "content": content,
        "tool_calls": [
            {"id": c["id"], "type": "function",
             "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
            for c in calls
        ],
    }]
    if calls:
        await _record(
            state, "Think", content or "正在决定下一步工具调用…", "", "", tokens,
            int((time.perf_counter() - started) * 1000),
        )
    else:
        state["report"] = content
        state["has_tool_calls"] = False
        await _record(
            state, "Report", "基于真实执行结果给出最终答复", "", content, tokens,
            int((time.perf_counter() - started) * 1000),
        )
    return state


async def tool_node(state: AgentState) -> AgentState:
    """真实执行模型选择的每一个工具，并将结果作为 tool 消息回灌。"""
    calls = state["last_tool_calls"]
    if not calls:
        state["has_tool_calls"] = False
        return state
    tool_messages: list[dict] = []
    for call in calls:
        started = time.perf_counter()
        name = call["name"]
        args = call.get("arguments") or {}
        observation, ok = await execute_tool_call(state["tool_executors"], name, args)
        action = f"{name}({json.dumps(args, ensure_ascii=False, default=str)[:800]})"
        tool_messages.append({
            "role": "tool",
            "tool_call_id": call.get("id", ""),
            "name": name,
            "content": observation,
            "_task_id": state.get("task_id", ""),
        })
        await _record(
            state, "Tool",
            "工具真实执行" + ("" if ok else "（返回错误，模型可据此修正）"),
            action, observation, 0, int((time.perf_counter() - started) * 1000),
        )
    state["messages"] = state["messages"] + tool_messages
    state["last_tool_calls"] = []
    state["has_tool_calls"] = True
    return state


async def finish_node(state: AgentState) -> AgentState:
    """达到最大轮次时基于真实轨迹收束回答，不额外制造固定阶段。"""
    if state["report"]:
        return state
    started = time.perf_counter()
    system = "你是企业分析助手。仅基于以上真实工具输出给出结构化 Markdown 结论，并说明已达最大工具轮次。"
    resp = await state["gateway"].chat(
        ChatRequest(
            model=state["model_name"],
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": f"原始目标：{state['input_text']}\n请给出当前结论。"}],
            temperature=0.3,
            max_tokens=state.get("max_output_tokens"),
        ),
        state["principal"],
    )
    content = resp["choices"][0]["message"]["content"]
    tokens = int(resp.get("usage", {}).get("total_tokens", 0))
    state["report"] = content
    await _record(state, "Report", "汇总已执行的工具结果并收束答复", "", content, tokens,
                  int((time.perf_counter() - started) * 1000))
    return state


def route_after_tool(state: AgentState) -> str:
    if state["has_tool_calls"] and state["rounds"] < state["max_steps"]:
        return "reason_step"
    return "finish_node"


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("reason_step", reason_node)
    graph.add_node("tool_step", tool_node)
    graph.add_node("finish_node", finish_node)
    graph.set_entry_point("reason_step")
    graph.add_edge("reason_step", "tool_step")
    graph.add_conditional_edges(
        "tool_step", route_after_tool,
        {"reason_step": "reason_step", "finish_node": "finish_node"},
    )
    graph.add_edge("finish_node", END)
    return graph.compile()
