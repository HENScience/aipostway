"""Claude Code 式自主 Agent 循环：模型推理(Function Calling) ↔ 真实工具/沙箱执行。

不预设固定阶段与步骤数量：由模型自主决定何时思考、调用哪些工具、调用几轮，
直到模型不再请求工具即输出最终答复；推理意图、工具启动与工具结果实时写入审计轨迹与 SSE。
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents.db_connector import DIALECT_SPECS as _DIALECT_SPECS
from app.agents.tools import (
    MAX_SQL_RESULT_CHARS, SQL_RESULT_TOOLS, compact_observation_for_model, execute_tool_call,
)
from app.core.redis import is_task_cancelled, take_task_instructions
from app.core.text_clean import has_control_markup, sanitize_model_text
from app.gateway.schemas import ChatRequest


class TaskCancelledError(Exception):
    """用户手动暂停任务，worker 应安全收束并保留已完成轨迹。"""


async def _check_cancelled(state: AgentState) -> None:
    if await is_task_cancelled(state.get("task_id", "")):
        raise TaskCancelledError("任务已手动暂停")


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
    need_correction: bool
    principal: Any
    gateway: Any
    on_step: Any


def _is_bad_final(text: str) -> bool:
    """识别不能直接作为最终答复的异常输出：控制标记、空内容或超长原始 URL 列表。"""
    if not text or len(text.strip()) < 8:
        return True
    if has_control_markup(text):
        return True
    tokens = re.findall(r"\S+", text)
    if tokens and len(max(tokens, key=len)) > 800 and len(re.findall(r"[\u4e00-\u9fff]", text)) < 40:
        return True
    return False


def _short_title(text: str, fallback: str) -> str:
    """从模型真实输出中提取首句作为动态步骤标题，避免固定阶段名。"""
    first = next((ln.strip() for ln in (text or "").splitlines() if ln.strip()), "")
    first = re.sub(r"[#*`>\[\]|]+", "", first).strip()
    return (first[:70] + ("…" if len(first) > 70 else "")) or fallback


def _tool_title(name: str, args: dict) -> str:
    """按真实工具意图生成一句自然动作描述，避免机械的「工具名 · 参数」格式。"""
    a = args or {}
    if name == "run_python":
        return f"运行 Python 脚本 {str(a.get('filename') or 'main.py')[:40]}"
    if name == "run_command":
        return f"执行命令 {str(a.get('command') or '')[:56]}"
    if name == "write_file":
        return f"写入文件 {str(a.get('path') or '')[:56]}"
    if name == "read_file":
        return f"读取 {str(a.get('path') or '')[:56]}"
    if name == "list_files":
        p = str(a.get('path') or '')
        return "查看报告文件列表" if p.strip('/') == 'reports' else f"查看 {p or '工作区'} 目录"
    if name == "save_report":
        return f"生成报告《{str(a.get('title') or '分析报告')[:40]}》"
    if name == "calculator":
        return f"计算 {str(a.get('expression') or '')[:56]}"
    if name == "analyze_text":
        return "分析文本内容"
    if name == "http_get":
        return f"请求 {str(a.get('url') or '')[:70]}"
    if name == "get_skill_spec":
        return f"查看 Skill 规范 {str(a.get('name') or '')[:40]}"
    if name == "generate_semantic_sql":
        return "依据业务字段生成语义 SQL"
    if name == "query_dataset_sql":
        return "生成可执行 SQL 并只读查询数据集"
    if name.startswith("search_"):
        return f"检索知识：{str(a.get('query') or '')[:48]}"
    if name.startswith("mcp__"):
        return f"调用 MCP 能力 {name.split('__', 2)[-1][:48]}"
    return f"执行 {name}"


def _system_instruction(state: AgentState) -> str:
    base = state["system_prompt"] or "你是企业智能分析助手，基于可验证的工具结果给出结论。"
    tools = ", ".join(s["function"]["name"] for s in state["tool_schemas"])
    parts = [
        base,
        "你可以自主决定直接回答或调用工具；涉及数值计算、数据分析、文件与网络事实时，必须调用工具获取真实结果，禁止编造工具输出。",
        f"可用工具：{tools or '（无）'}",
        "工作风格参考 Claude Code：先简短说明当前意图，再逐步调用工具，每步根据真实结果决定下一步，最后给出清晰、结构化的 Markdown 答复。",
        "若需编写并运行程序/脚本，使用 run_python 或 write_file + run_command；代码在任务专属本地安全目录执行，默认断网、非 root、禁止访问宿主密钥与工作区外文件，超时与资源受限，不要尝试绕过沙箱。",
        "报告文件链接由平台在答复区外单独展示，严禁在最终答复或报告正文中写入任何指向报告文件的链接、签名 URL 或 reports/xxx.md 路径，也不要输出「报告文件链接：」之类提示语。",
        "工具调用只能使用平台标准 Function Calling 接口，严禁在正文里编写 <tool_call>、<param_key>、<param_value> 等 XML 标记，也不要输出 @image#、@long-text、<long_text_quote> 等控制符。",
        "单次 http_get 请求的 URL 不超过 2000 字符；批量查询代码时每组不超过 20 个，分批调用并逐步核对真实返回内容。",
    ]
    mcp_tool_names = [
        s["function"]["name"] for s in state["tool_schemas"]
        if str(s.get("function", {}).get("name", "")).startswith("mcp__")
    ]
    if mcp_tool_names:
        parts.append(
            "本轮用户通过输入框引用了外部 MCP 服务工具（名称以 mcp__ 开头）：参数以工具 schema 为准；"
            "若调用提示工具不存在或参数校验失败，说明第三方服务可能已变更，请如实说明并改用其他可用工具，禁止编造调用结果。"
        )
    if state["resources"]:
        res = []
        for r in state["resources"]:
            meta = r.get("meta_json") or {}
            if meta.get("enabled") is False:
                continue
            db_type = str(meta.get("db_type") or "file")
            dialect = _DIALECT_SPECS.get(db_type, {})
            detail = f"，数据库类型：{dialect.get('label', db_type)}"
            if meta.get("rows") is not None:
                detail = f"，{meta['rows']} 行 × {meta.get('columns', 0)} 列"
            desc = str(meta.get("description") or "")
            if desc:
                detail += f"，数据描述：{desc[:200]}"
            elif meta.get("source_comment"):
                detail += f"，表说明：{str(meta['source_comment'])[:120]}"
            fm = meta.get("field_meta") or {}
            mapping = []
            for f in (meta.get("fields") or [])[:60]:
                info = fm.get(f) if isinstance(fm, dict) else {}
                label = (info or {}).get("label_zh") or (info or {}).get("source_comment") or ""
                note = (info or {}).get("description") or ""
                mapping.append(f"{f}→{label}" + (f"（{note}）" if note else "") if label else f)
            if mapping:
                detail += "，字段中文词典：" + "；".join(mapping)
            res.append(f"{meta.get('display_name') or r['name']}({r['resource_type']}:{r['uri']}{detail})")
        if res:
            parts.append(
                "已授权数据表、数据描述与字段中文词典（请依据数据描述判断该表是否与服务问题相关，决定是否采用；用户维护的中文名/说明代表业务口径，统计时必须按此理解字段含义）："
                + "; ".join(res)[:8000]
                + "；使用 get_table_models 查看完整字段词典、数据描述与各数据源的数据库类型；query_data_table 按条件只读查询；"
                + "数据源中的表仅支持只读查询，严禁尝试修改、删除、写入源库表或执行任何危险 SQL；"
                + "本地文件也可使用 list_files 查看路径，再用 read_file / analyze_text 分析真实数据。"
            )
        dialect_lines = [
            f"- {k}（{v['label']}）：{v['hint']}"
            for k, v in _DIALECT_SPECS.items()
            if k != "file"
        ]
        parts.append(
            "涉及数据表查数/统计问题时，严格按两阶段 SQL 流程执行：\n"
            "1) 先调用 generate_semantic_sql：依据用户问题、数据描述与业务字段中文词典，用中文业务名写出只读「语义 SQL」，"
            "同时获取各目标表的数据库类型、方言规则与物理字段映射；\n"
            "2) 再调用 query_dataset_sql：把语义 SQL 翻译为该数据源实际数据库方言的可执行只读 SQL 并传入 semantic_sql 与 sql 真实查询，"
            "严禁编造查询结果；仅支持 SELECT / WITH，仅可引用已授权表与字段。\n"
            "各数据库方言规则（生成可执行 SQL 时必须与目标表的数据库类型一致）：\n"
            + "\n".join(dialect_lines)
        )
    return "\n".join(parts)


async def _record(
    state: AgentState, phase: str, thought: str, action: str,
    observation: str, tokens: int, latency_ms: int,
    *,
    step_id: str | None = None,
    status: str = "done",
    tool_name: str = "",
    title: str = "",
) -> str:
    if not step_id:
        state["step_no"] += 1
    state["tokens"] += tokens
    # 查数类工具保留完整 SQL 参数与结果 JSON，供前端展示语义 SQL、实际执行 SQL 与结果表格
    if tool_name in SQL_RESULT_TOOLS:
        act_text, obs_text = action[:16000], observation[:MAX_SQL_RESULT_CHARS]
    else:
        act_text, obs_text = action[:6000], observation[:12000]
    return await state["on_step"](
        state["step_no"], phase,
        thought[:6000], act_text, obs_text, tokens, latency_ms,
        step_id=step_id,
        status=status,
        round=state["rounds"],
        tool_name=tool_name,
        title=title[:160],
    )


async def _inject_appended_instructions(state: AgentState) -> None:
    """把用户在任务执行中追加的新要求注入下一轮推理上下文，并留下可见轨迹。"""
    for text in await take_task_instructions(state.get("task_id", "")):
        state["messages"] = state["messages"] + [{
            "role": "user",
            "content": "用户在当前任务执行过程中补充了新要求，请务必在后续推理与最终答复中纳入：\n" + text,
        }]
        await _record(state, "Think", text, "", "", 0, 0,
                      title=f"追加要求：{_short_title(text, '新要求')}")


async def reason_node(state: AgentState) -> AgentState:
    """模型自主思考并决定是否发起工具调用；无工具调用时输出即最终答复。"""
    await _check_cancelled(state)
    await _inject_appended_instructions(state)
    started = time.perf_counter()
    current_round = state["rounds"] + 1
    state["need_correction"] = False
    pending_id = await _record(
        state, "Think", "", "", "", 0, 0,
        status="running", title="正在思考…",
    )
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
    await _check_cancelled(state)
    content = resp.get("content") or ""
    calls = resp.get("tool_calls") or []
    tokens = int(resp.get("usage", {}).get("total_tokens", 0))
    state["rounds"] = current_round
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
    latency = int((time.perf_counter() - started) * 1000)
    if calls:
        title = _short_title(content, "正在思考…")
        await _record(state, "Think", content, "", "", tokens, latency, step_id=pending_id, title=title)
    else:
        clean = sanitize_model_text(content) or ""
        if _is_bad_final(clean) and current_round < state["max_steps"]:
            state["need_correction"] = True
            state["messages"] = state["messages"] + [{
                "role": "user",
                "content": (
                    "上一步输出包含未执行的工具标记、异常控制符或超长原始地址，不能作为最终报告。"
                    "请改用标准 Function Calling 工具完成数据获取，或仅基于已获得的真实工具结果输出简洁、"
                    "结构化的 Markdown 报告，不要输出任何 XML 工具标记或控制符。"
                ),
            }]
            await _record(
                state, "Think", "输出含未解析标记，正在重新整理答复", "", "", tokens, latency,
                step_id=pending_id, status="error", title="重新整理答复",
            )
        else:
            state["report"] = clean
            state["has_tool_calls"] = False
            await _record(
                state, "Report", "基于真实工具结果整理最终答复", "", clean, tokens, latency,
                step_id=pending_id, title=_short_title(clean, "生成最终答复"),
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
        await _check_cancelled(state)
        started = time.perf_counter()
        name = call["name"]
        args = call.get("arguments") or {}
        # SQL 相关工具保留完整语句，便于前端直接展示语义 SQL 与可执行 SQL
        action_limit = 16000 if name in SQL_RESULT_TOOLS else 800
        action = f"{name}({json.dumps(args, ensure_ascii=False, default=str)[:action_limit]})"
        pending_id = await _record(
            state, "Action", "", action, "", 0, 0,
            status="running", tool_name=name, title=_tool_title(name, args),
        )
        observation, ok = await execute_tool_call(state["tool_executors"], name, args)
        await _check_cancelled(state)
        tool_messages.append({
            "role": "tool",
            "tool_call_id": call.get("id", ""),
            "name": name,
            # 模型侧压缩为合法 JSON；完整结果随轨迹落盘供前端表格展示
            "content": compact_observation_for_model(name, observation),
            "_task_id": state.get("task_id", ""),
        })
        await _record(
            state, "Tool",
            "" if ok else "工具返回错误，模型可据此修正策略",
            action, observation, 0, int((time.perf_counter() - started) * 1000),
            step_id=pending_id, status="done" if ok else "error", tool_name=name,
        )
    state["messages"] = state["messages"] + tool_messages
    state["last_tool_calls"] = []
    state["has_tool_calls"] = True
    return state


async def finish_node(state: AgentState) -> AgentState:
    """达到最大轮次时基于真实轨迹收束回答，不额外制造固定阶段。"""
    await _check_cancelled(state)
    if state["report"]:
        return state
    started = time.perf_counter()
    current_task = state.get("task_id", "")
    observations = [
        f"[{m.get('name') or 'tool'}] {str(m.get('content', ''))[:1500]}"
        for m in state["messages"]
        if m.get("role") == "tool" and (not current_task or m.get("_task_id") == current_task)
    ]
    grounding = "\n\n".join(observations[-12:])[:8000]
    system = "你是企业分析助手。仅基于提供的真实工具输出给出结构化 Markdown 结论，并说明已达最大工具轮次；禁止编造工具结果与输出控制标记。"
    resp = await state["gateway"].chat(
        ChatRequest(
            model=state["model_name"],
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": (
                          f"原始目标：{state['input_text']}\n\n"
                          f"真实工具结果：\n{grounding or '（本次未获得有效工具结果，请如实说明）'}\n\n"
                          "请给出当前结论。"
                      )}],
            temperature=0.3,
            max_tokens=state.get("max_output_tokens"),
        ),
        state["principal"],
    )
    content = sanitize_model_text(resp["choices"][0]["message"]["content"]) or ""
    tokens = int(resp.get("usage", {}).get("total_tokens", 0))
    state["report"] = content
    await _record(state, "Report", "汇总已执行的工具结果并收束答复", "", content, tokens,
                  int((time.perf_counter() - started) * 1000), title="汇总真实结果并收束答复")
    return state


def route_after_tool(state: AgentState) -> str:
    if state["rounds"] < state["max_steps"] and (state["has_tool_calls"] or state.get("need_correction")):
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
