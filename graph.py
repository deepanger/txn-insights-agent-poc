from __future__ import annotations

from pathlib import Path

import duckdb
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from langgraph.graph import END, START, StateGraph

from llm_utils import LLMConfigError, plan_tool_call_mock, plan_tool_call_with_claude
from state import InvestigationState
from tool_registry import ensure_tool_allowed, get_allowed_tools, load_registry


def _render_sql(template_name: str, customer_id: str, transactions_path: str, min_amount: float, limit: int) -> str:
    env = Environment(
        loader=FileSystemLoader("templates"),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template(template_name)
    return template.render(
        customer_id=customer_id,
        transactions_path=transactions_path,
        min_amount=min_amount,
        limit=limit,
    )


def _load_profile_node(state: InvestigationState) -> InvestigationState:
    tx_path = Path(state["transactions_path"])
    if not tx_path.exists():
        raise ValueError(f"transactions file not found: {tx_path}")
    return state


def _bind_toolset_node(state: InvestigationState) -> InvestigationState:
    registry = load_registry(state["registry_path"])
    tool_config = ensure_tool_allowed(registry, state["risk_label"], state["tool_name"])
    allowed_tools = get_allowed_tools(registry, state["risk_label"])
    return {"tool_config": tool_config, "allowed_tools": allowed_tools}


def _plan_node(state: InvestigationState) -> InvestigationState:
    defaults = state["tool_config"].get("defaults", {})
    use_llm = bool(state.get("use_llm", False))

    planner_output = plan_tool_call_mock(state["tool_name"], defaults)
    if use_llm:
        try:
            planner_output = plan_tool_call_with_claude(
                risk_label=state["risk_label"],
                customer_id=state["customer_id"],
                allowed_tools=state.get("allowed_tools", [state["tool_name"]]),
                selected_tool=state["tool_name"],
                defaults=defaults,
                model=state.get("llm_model"),
                env_file=state.get("env_file", ".env"),
            )
        except (LLMConfigError, ValueError, Exception):
            # Fail open into deterministic mock plan for local runs.
            planner_output = plan_tool_call_mock(state["tool_name"], defaults)

    planned_params = planner_output.get("params", {}) if isinstance(planner_output, dict) else {}
    min_amount = state.get("min_amount")
    if min_amount is None:
        min_amount = planned_params.get("min_amount", defaults.get("min_amount", 1000))

    limit = state.get("limit")
    if limit is None:
        limit = planned_params.get("limit", defaults.get("limit", 50))
    min_amount = float(min_amount)
    limit = int(limit)

    template_path = state["tool_config"].get("template", "templates/round_amt.sql")
    template_name = Path(template_path).name

    sql = _render_sql(
        template_name=template_name,
        customer_id=state["customer_id"],
        transactions_path=state["transactions_path"],
        min_amount=min_amount,
        limit=limit,
    )
    return {"sql": sql, "planner_output": planner_output}


def _act_node(state: InvestigationState) -> InvestigationState:
    conn = duckdb.connect()
    try:
        cur = conn.execute(state["sql"])
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        return {"columns": cols, "rows": rows}
    finally:
        conn.close()


def _observe_node(state: InvestigationState) -> InvestigationState:
    cols = state["columns"]
    rows = state["rows"]
    row_count = len(rows)

    sample_ids: list[str] = []
    if row_count > 0 and "txn_id" in cols:
        idx = cols.index("txn_id")
        sample_ids = [str(r[idx]) for r in rows[:5]]

    return {"row_count": row_count, "sample_txn_ids": sample_ids}


def _report_node(state: InvestigationState) -> InvestigationState:
    if state["row_count"] == 0:
        summary = "no anomaly"
    else:
        summary = "found suspicious round-amount transactions"
    return {"summary": summary}


def build_graph():
    g = StateGraph(InvestigationState)
    g.add_node("load_profile", _load_profile_node)
    g.add_node("bind_toolset", _bind_toolset_node)
    g.add_node("plan", _plan_node)
    g.add_node("act", _act_node)
    g.add_node("observe", _observe_node)
    g.add_node("report", _report_node)

    g.add_edge(START, "load_profile")
    g.add_edge("load_profile", "bind_toolset")
    g.add_edge("bind_toolset", "plan")
    g.add_edge("plan", "act")
    g.add_edge("act", "observe")
    g.add_edge("observe", "report")
    g.add_edge("report", END)

    return g.compile()


def run_investigation(initial_state: InvestigationState) -> InvestigationState:
    app = build_graph()
    out = app.invoke(initial_state)
    return out
