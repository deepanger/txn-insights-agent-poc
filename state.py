from __future__ import annotations

from typing import Any
from typing_extensions import TypedDict


class InvestigationState(TypedDict, total=False):
    customer_id: str
    risk_label: str
    tool_name: str
    registry_path: str
    transactions_path: str
    min_amount: float | None
    limit: int | None
    use_llm: bool
    llm_model: str | None
    env_file: str

    tool_config: dict[str, Any]
    allowed_tools: list[str]
    planner_output: dict[str, Any]
    sql: str
    columns: list[str]
    rows: list[tuple[Any, ...]]

    row_count: int
    sample_txn_ids: list[str]
    summary: str
