from __future__ import annotations

from typing import Annotated, Any
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from typing_extensions import TypedDict


class InvestigationState(TypedDict, total=False):
    # Inputs
    customer_id: str
    risk_label: str
    registry_path: str
    transactions_path: str
    kyc_path: str
    use_llm: bool
    llm_model: str | None
    env_file: str
    max_iterations: int
    allow_free_sql: bool

    # Runtime
    messages: Annotated[list[AnyMessage], add_messages]
    iteration: int
    done: bool
    allowed_tools: list[str]
    customer_profile: dict[str, Any]
    txn_profile: dict[str, Any]
    risk_label_guidance: str
    risk_label_definition: dict[str, Any]
    tool_strategy_hints: dict[str, Any]
    planning_feedback: str
    planner_source: str
    planner_action: dict[str, Any]
    stop_reason: str
    last_error: str

    # Observations and output
    tool_observations: list[dict[str, Any]]
    final_summary: str
    final_report: str
    final_txn_ids: list[str]
