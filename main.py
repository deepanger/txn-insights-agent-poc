#!/usr/bin/env python3
"""AML POC entrypoint backed by LangGraph state flow."""

from __future__ import annotations

import argparse
from pathlib import Path

from graph import run_investigation
from state import InvestigationState


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run AML investigation")
    parser.add_argument("--customer-id", required=True, help="Customer ID to investigate")
    parser.add_argument("--risk-label", required=True, help="Single risk label per run")
    parser.add_argument("--tool-name", default="tool_round_amount_txn", help="Tool to execute")
    parser.add_argument("--registry", default="tool_registry.yaml", help="Tool registry path")
    parser.add_argument("--transactions", default="data/poc_transactions.csv", help="Transactions CSV path")
    parser.add_argument("--min-amount", type=float, default=None, help="Minimum amount for check")
    parser.add_argument("--limit", type=int, default=None, help="Max rows to return")
    parser.add_argument("--use-llm", action="store_true", help="Use Claude planner via dotenv config")
    parser.add_argument("--llm-model", default=None, help="Override Claude model")
    parser.add_argument("--env-file", default=".env", help="dotenv file path")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    state: InvestigationState = {
        "customer_id": args.customer_id,
        "risk_label": args.risk_label,
        "tool_name": args.tool_name,
        "registry_path": args.registry,
        "transactions_path": str(Path(args.transactions)),
        "min_amount": args.min_amount,
        "limit": args.limit,
        "use_llm": args.use_llm,
        "llm_model": args.llm_model,
        "env_file": args.env_file,
    }

    try:
        out = run_investigation(state)
    except Exception as e:
        raise SystemExit(str(e)) from e

    print(f"risk_label={args.risk_label}")
    print(f"customer_id={args.customer_id}")
    print(f"planner={out.get('planner_output', {})}")
    print(f"row_count={out.get('row_count', 0)}")
    print(f"sample_txn_ids={out.get('sample_txn_ids', [])}")
    print(f"summary={out.get('summary', 'unknown')}")


if __name__ == "__main__":
    main()
