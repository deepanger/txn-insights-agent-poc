from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from llm_utils import (
    LLMConfigError,
    fallback_finalize,
    plan_next_action_mock,
    plan_next_action_with_claude,
    summarize_report_mock,
    summarize_report_with_claude,
)
from state import InvestigationState
from tool_registry import (
    ToolRegistryError,
    get_allowed_tools,
    get_tool_config,
    load_registry,
    validate_tool_args,
)
from tools_sql import TOOL_MAP


def _init_context_node(state: InvestigationState) -> InvestigationState:
    tx_path = Path(state["transactions_path"])
    if not tx_path.exists():
        raise ValueError(f"transactions file not found: {tx_path}")

    registry = load_registry(state["registry_path"])
    allowed_tools = get_allowed_tools(registry, state["risk_label"])

    return {
        "allowed_tools": allowed_tools,
        "messages": [
            SystemMessage(content="You are an AML ReAct agent. Use tools or finalize."),
            HumanMessage(content=f"Investigate customer={state['customer_id']} risk_label={state['risk_label']}"),
        ],
        "iteration": 0,
        "done": False,
        "tool_observations": [],
        "final_txn_ids": [],
        "stop_reason": "",
        "last_error": "",
    }


def _agent_node(state: InvestigationState) -> InvestigationState:
    if state.get("done"):
        return {}

    try:
        if state.get("use_llm", False):
            action = plan_next_action_with_claude(
                risk_label=state["risk_label"],
                customer_id=state["customer_id"],
                allowed_tools=state.get("allowed_tools", []),
                tool_observations=state.get("tool_observations", []),
                iteration=state.get("iteration", 0),
                model=state.get("llm_model"),
                env_file=state.get("env_file", ".env"),
            )
        else:
            action = plan_next_action_mock(
                allowed_tools=state.get("allowed_tools", []),
                customer_id=state["customer_id"],
                transactions_path=state["transactions_path"],
            )
    except (LLMConfigError, ValueError, Exception):
        action = plan_next_action_mock(
            allowed_tools=state.get("allowed_tools", []),
            customer_id=state["customer_id"],
            transactions_path=state["transactions_path"],
        )

    if action.get("action") == "finalize":
        final = fallback_finalize(action.get("reason", "planner finalized"))
        return {
            "done": True,
            "stop_reason": final["reason"],
            "messages": [AIMessage(content=json.dumps(final))],
        }

    tool_name = action.get("tool_name")
    arguments = action.get("arguments", {})
    if tool_name not in state.get("allowed_tools", []):
        return {
            "done": True,
            "stop_reason": f"tool not allowed: {tool_name}",
            "last_error": f"tool not allowed: {tool_name}",
            "messages": [AIMessage(content=json.dumps(fallback_finalize("tool not allowed")))],
        }

    try:
        registry = load_registry(state["registry_path"])
        cfg = get_tool_config(registry, tool_name)
        merged_args = dict(cfg.get("defaults", {}))
        merged_args.update(arguments)
        merged_args["customer_id"] = state["customer_id"]
        merged_args["transactions_path"] = state["transactions_path"]

        if cfg.get("kind") == "free_sql" and not bool(state.get("allow_free_sql", False)):
            return {
                "done": True,
                "stop_reason": "free_sql disabled",
                "last_error": "free_sql disabled",
                "messages": [AIMessage(content=json.dumps(fallback_finalize("free_sql disabled")))],
            }

        ok, reason = validate_tool_args(cfg, merged_args)
        if not ok:
            return {
                "done": True,
                "stop_reason": f"bad tool args: {reason}",
                "last_error": reason,
                "messages": [AIMessage(content=json.dumps(fallback_finalize(reason)))],
            }
    except ToolRegistryError as e:
        return {
            "done": True,
            "stop_reason": str(e),
            "last_error": str(e),
            "messages": [AIMessage(content=json.dumps(fallback_finalize(str(e))))],
        }

    tool_call_id = f"call_{state.get('iteration', 0) + 1}"
    ai_msg = AIMessage(
        content="",
        tool_calls=[
            {
                "id": tool_call_id,
                "name": tool_name,
                "args": merged_args,
            }
        ],
    )
    return {"messages": [ai_msg]}


def _observe_node(state: InvestigationState) -> InvestigationState:
    messages = state.get("messages", [])
    if not messages:
        return {}

    last = messages[-1]
    if not isinstance(last, ToolMessage):
        return {}

    content = last.content
    if isinstance(content, list):
        text = "\n".join(str(c) for c in content)
    else:
        text = str(content)

    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        payload = {
            "tool_name": "unknown",
            "args": {},
            "row_count": 0,
            "sample_txn_ids": [],
            "summary": "tool returned non-json payload",
            "error": text,
        }

    obs = {
        "iteration": state.get("iteration", 0) + 1,
        "tool_name": payload.get("tool_name", "unknown"),
        "args": payload.get("args", {}),
        "row_count": payload.get("row_count", 0),
        "sample_txn_ids": payload.get("sample_txn_ids", []),
        "summary": payload.get("summary", ""),
    }
    if "error" in payload:
        obs["error"] = payload["error"]

    merged = list(state.get("tool_observations", []))
    merged.append(obs)

    all_ids = []
    for item in merged:
        all_ids.extend(item.get("sample_txn_ids", []))

    return {
        "tool_observations": merged,
        "iteration": state.get("iteration", 0) + 1,
        "final_txn_ids": all_ids[:20],
    }


def _decide_node(state: InvestigationState) -> InvestigationState:
    if state.get("done"):
        return {}

    max_it = int(state.get("max_iterations", 3))
    cur = int(state.get("iteration", 0))
    if cur >= max_it:
        return {"done": True, "stop_reason": f"max_iterations={max_it}"}

    observations = state.get("tool_observations", [])
    if observations and observations[-1].get("row_count", 0) == 0 and cur >= 1:
        return {"done": True, "stop_reason": "no useful results"}

    return {}


def _route_after_decide(state: InvestigationState) -> str:
    return "summary" if state.get("done") else "agent"


def _route_after_agent(state: InvestigationState) -> str:
    return "summary" if state.get("done") else "tools"


def _to_transcript(messages: list[Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        role = "unknown"
        if isinstance(m, SystemMessage):
            role = "system"
        elif isinstance(m, HumanMessage):
            role = "human"
        elif isinstance(m, AIMessage):
            role = "ai"
        elif isinstance(m, ToolMessage):
            role = "tool"
        out.append(
            {
                "role": role,
                "content": str(getattr(m, "content", "")),
                "tool_calls": getattr(m, "tool_calls", None),
            }
        )
    return out


def _summary_node(state: InvestigationState) -> InvestigationState:
    observations = state.get("tool_observations", [])
    txn_ids = state.get("final_txn_ids", [])
    transcript = _to_transcript(state.get("messages", []))

    if state.get("use_llm", False):
        try:
            report = summarize_report_with_claude(
                customer_id=state["customer_id"],
                risk_label=state["risk_label"],
                tool_observations=observations,
                candidate_txn_ids=txn_ids,
                transcript=transcript,
                model=state.get("llm_model"),
                env_file=state.get("env_file", ".env"),
            )
        except Exception:
            report = summarize_report_mock(
                customer_id=state["customer_id"],
                risk_label=state["risk_label"],
                tool_observations=observations,
                candidate_txn_ids=txn_ids,
            )
    else:
        report = summarize_report_mock(
            customer_id=state["customer_id"],
            risk_label=state["risk_label"],
            tool_observations=observations,
            candidate_txn_ids=txn_ids,
        )

    total = sum(int(o.get("row_count", 0)) for o in observations)
    final_summary = "no anomaly" if total == 0 else f"found suspicious activity across {len(observations)} tool calls"
    return {"final_report": report, "final_summary": final_summary}


def build_graph():
    tools = [TOOL_MAP[name] for name in TOOL_MAP]
    tool_node = ToolNode(tools)

    g = StateGraph(InvestigationState)
    g.add_node("init_context", _init_context_node)
    g.add_node("agent", _agent_node)
    g.add_node("tools", tool_node)
    g.add_node("observe", _observe_node)
    g.add_node("decide", _decide_node)
    g.add_node("summary", _summary_node)

    g.add_edge(START, "init_context")
    g.add_edge("init_context", "agent")
    g.add_conditional_edges("agent", _route_after_agent, {"tools": "tools", "summary": "summary"})
    g.add_edge("tools", "observe")
    g.add_edge("observe", "decide")
    g.add_conditional_edges("decide", _route_after_decide, {"agent": "agent", "summary": "summary"})
    g.add_edge("summary", END)

    return g.compile()


def run_investigation(initial_state: InvestigationState) -> InvestigationState:
    app = build_graph()
    return app.invoke(initial_state)
