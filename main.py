#!/usr/bin/env python3
"""AML POC entrypoint backed by LangGraph state flow."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from graph import run_investigation
from state import InvestigationState


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run AML investigation")
    parser.add_argument("--customer-id", required=True, help="Customer ID to investigate")
    parser.add_argument("--risk-label", required=True, help="Single risk label per run")
    parser.add_argument("--registry", default="tool_registry.yaml", help="Tool registry path")
    parser.add_argument("--transactions", default="data/poc_transactions.csv", help="Transactions CSV path")
    parser.add_argument("--kyc", default="data/poc_kyc.csv", help="KYC CSV path")
    parser.add_argument("--use-llm", action="store_true", help="Use Gemini planner via dotenv config")
    parser.add_argument("--llm-model", default=None, help="Override Gemini model")
    parser.add_argument("--env-file", default=".env", help="dotenv file path")
    parser.add_argument("--max-iterations", type=int, default=3, help="Maximum tool iterations")
    parser.add_argument("--allow-free-sql", action="store_true", help="Allow freeform SQL where-clause tool")
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging verbosity",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )

    state: InvestigationState = {
        "customer_id": args.customer_id,
        "risk_label": args.risk_label,
        "registry_path": args.registry,
        "transactions_path": str(Path(args.transactions)),
        "kyc_path": str(Path(args.kyc)),
        "use_llm": args.use_llm,
        "llm_model": args.llm_model,
        "env_file": args.env_file,
        "max_iterations": args.max_iterations,
        "allow_free_sql": args.allow_free_sql,
    }

    try:
        out = run_investigation(state)
    except Exception as e:
        raise SystemExit(str(e)) from e

    print(f"risk_label={args.risk_label}")
    print(f"customer_id={args.customer_id}")
    print(f"iterations={out.get('iteration', 0)}")
    print(f"stop_reason={out.get('stop_reason', '')}")
    print(f"planner_source={out.get('planner_source', '')}")
    print(f"planner_action={out.get('planner_action', {})}")
    print(f"customer_profile={out.get('customer_profile', {})}")
    print(f"txn_profile={out.get('txn_profile', {})}")
    print(f"tool_observations={out.get('tool_observations', [])}")
    print(f"summary={out.get('final_summary', 'unknown')}")
    print(f"sample_txn_ids={out.get('final_txn_ids', [])[:10]}")
    print("report=")
    print(out.get("final_report", ""))


if __name__ == "__main__":
    main()
