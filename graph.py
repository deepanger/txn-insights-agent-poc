from __future__ import annotations

from pathlib import Path
from typing import Any

import duckdb
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from langgraph.graph import END, START, StateGraph

from state import InvestigationState
from tool_registry import ensure_tool_allowed, load_registry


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
    return {"tool_config": tool_config}


def _plan_node(state: InvestigationState) -> InvestigationState:
    defaults = state["tool_config"].get("defaults", {})
    min_amount = state.get("min_amount")
    if min_amount is None:
        min_amount = float(defaults.get("min_amount", 1000))

    limit = state.get("limit")
    if limit is None:
        limit = int(defaults.get("limit", 50))

    template_path = state["tool_config"].get("template", "templates/round_amt.sql")
    template_name = Path(template_path).name

    sql = _render_sql(
        template_name=template_name,
        customer_id=state["customer_id"],
        transactions_path=state["transactions_path"],
        min_amount=min_amount,
        limit=limit,
    )
    return {"sql": sql}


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
