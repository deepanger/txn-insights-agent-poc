from __future__ import annotations

from typing import Any

RISK_LABEL_SPECS: dict[str, dict[str, Any]] = {
    "round_amount": {
        "definition": (
            "Detect suspicious behavior where transaction amounts are unnaturally round "
            "(e.g., 1000, 5000, 13817.00 treated as integer-valued amount) and exceed "
            "a business threshold for the customer profile."
        ),
        "investigation_objective": (
            "Confirm whether observed round-value transactions are isolated normal behavior "
            "or repeated high-risk patterns requiring escalation."
        ),
        "signals": [
            "High count or ratio of integer amounts",
            "Repeated round amounts in short intervals",
            "Large round outbound cash-like payments",
            "Round transactions concentrated on few counterparties",
            "Persistent round patterns across month-level history",
        ],
        "playbook_steps": [
            {
                "step": 1,
                "goal": "Build monthly anomaly map first",
                "preferred_tools": ["tool_monthly_in_out_summary", "tool_monthly_burst_summary"],
                "notes": "Identify suspicious months before drilling into any specific transactions.",
            },
            {
                "step": 2,
                "goal": "Drill down on selected suspicious month",
                "preferred_tools": ["tool_round_amount_txn", "tool_time_window_txn", "tool_recent_spike"],
                "notes": "Pass target_month (YYYY-MM) when deeper investigation is needed.",
            },
            {
                "step": 3,
                "goal": "Check high-value concentration",
                "preferred_tools": [
                    "tool_high_value_txn",
                    "tool_counterparty_txn",
                    "tool_in_out_ratio",
                    "tool_linked_pattern",
                    "tool_sql_query_freeform",
                ],
                "notes": "Focus on outbound/cash patterns and key counterparties.",
            },
        ],
        "stop_conditions": [
            "Two consecutive iterations provide no new evidence",
            "Sufficient evidence with real txn_id has been collected",
            "Max iterations reached",
        ],
        "required_evidence": [
            "At least one real txn_id",
            "Amount/threshold relation",
            "Direction and counterparty context",
        ],
        "min_iterations_before_finalize": 2,
        "min_coverage_groups_before_finalize": 2,
        "min_iterations_before_no_result_stop": 2,
        "min_coverage_groups_before_no_result_stop": 2,
        "coverage_tool_groups": [
            ["tool_monthly_in_out_summary", "tool_monthly_burst_summary"],
            ["tool_round_amount_txn", "tool_frequency_summary", "tool_daily_agg"],
            ["tool_time_window_txn", "tool_recent_spike"],
            ["tool_counterparty_txn", "tool_top_counterparty"],
            ["tool_high_value_txn", "tool_in_out_ratio", "tool_linked_pattern", "tool_sql_query_freeform"],
        ],
    },
    "structuring": {
        "definition": (
            "Detect potential structuring/smurfing where funds are split into multiple "
            "transactions to avoid detection thresholds over short and medium time windows."
        ),
        "investigation_objective": (
            "Confirm whether transaction sequences indicate deliberate splitting across intraday and multi-day horizons."
        ),
        "signals": [
            "Multiple transfers in short period",
            "Amounts clustered just below common thresholds",
            "Repeated counterparties during burst window",
            "Total in window exceeds threshold while single txns remain lower",
            "Repeated near-threshold outflows across multiple days",
        ],
        "playbook_steps": [
            {
                "step": 1,
                "goal": "Build monthly burst map first",
                "preferred_tools": ["tool_monthly_burst_summary", "tool_monthly_in_out_summary"],
                "notes": "Use month-level aggregates to locate high-risk periods.",
            },
            {
                "step": 2,
                "goal": "Drill down on selected suspicious month",
                "preferred_tools": ["tool_structuring_burst", "tool_counterparty_txn", "tool_top_counterparty", "tool_linked_pattern"],
                "notes": "Pass target_month (YYYY-MM) and validate counterparty concentration.",
            },
            {
                "step": 3,
                "goal": "Validate aggregate significance and medium-term persistence",
                "preferred_tools": [
                    "tool_high_value_txn",
                    "tool_time_window_txn",
                    "tool_recent_spike",
                    "tool_in_out_ratio",
                    "tool_sql_query_freeform",
                ],
                "notes": "Use high-value and 30-day contextual checks to confirm sustained behavior.",
            },
        ],
        "stop_conditions": [
            "No burst/concentration evidence after repeated checks",
            "Enough linked txn_ids for escalation narrative",
            "Max iterations reached",
        ],
        "required_evidence": [
            "Burst window details",
            "Counterparty concentration",
            "Real txn_ids and amounts",
        ],
        "min_iterations_before_finalize": 2,
        "min_coverage_groups_before_finalize": 2,
        "min_iterations_before_no_result_stop": 3,
        "min_coverage_groups_before_no_result_stop": 2,
        "coverage_tool_groups": [
            ["tool_monthly_burst_summary", "tool_monthly_in_out_summary"],
            ["tool_structuring_burst", "tool_frequency_summary", "tool_daily_agg"],
            ["tool_counterparty_txn", "tool_top_counterparty", "tool_linked_pattern"],
            ["tool_high_value_txn", "tool_time_window_txn", "tool_recent_spike", "tool_in_out_ratio", "tool_sql_query_freeform"],
        ],
    },
}


def get_risk_label_spec(risk_label: str) -> dict[str, Any]:
    return RISK_LABEL_SPECS.get(
        risk_label,
        {
            "definition": "Use the provided risk label to drive tool selection.",
            "investigation_objective": "Collect sufficient evidence with real txn_id.",
            "signals": [],
            "playbook_steps": [],
            "stop_conditions": ["Max iterations reached"],
            "required_evidence": ["Real txn_id evidence"],
            "min_iterations_before_finalize": 2,
            "min_coverage_groups_before_finalize": 1,
            "min_iterations_before_no_result_stop": 1,
            "min_coverage_groups_before_no_result_stop": 1,
            "coverage_tool_groups": [],
        },
    )
