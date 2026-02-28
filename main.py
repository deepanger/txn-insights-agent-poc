#!/usr/bin/env python3
"""Minimal AML POC entrypoint (single-label, single-tool)."""

from __future__ import annotations

import argparse
from pathlib import Path

import duckdb
from jinja2 import Environment, FileSystemLoader, StrictUndefined

from tool_registry import ToolRegistryError, ensure_tool_allowed, load_registry


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a minimal AML investigation")
    parser.add_argument("--customer-id", required=True, help="Customer ID to investigate")
    parser.add_argument("--risk-label", required=True, help="Single risk label per run")
    parser.add_argument("--tool-name", default="tool_round_amount_txn", help="Tool to execute")
    parser.add_argument("--registry", default="tool_registry.yaml", help="Tool registry path")
    parser.add_argument("--transactions", default="data/poc_transactions.csv", help="Transactions CSV path")
    parser.add_argument("--min-amount", type=float, default=None, help="Minimum amount for round transaction check")
    parser.add_argument("--limit", type=int, default=None, help="Max rows to return")
    return parser.parse_args()


def render_sql(template_name: str, customer_id: str, transactions_path: str, min_amount: float, limit: int) -> str:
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


def run_round_amount_query(sql: str):
    conn = duckdb.connect()
    try:
        cur = conn.execute(sql)
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        return cols, rows
    finally:
        conn.close()


def main() -> None:
    args = parse_args()

    tx_path = Path(args.transactions)
    if not tx_path.exists():
        raise SystemExit(f"transactions file not found: {tx_path}")

    registry = load_registry(args.registry)
    try:
        tool_config = ensure_tool_allowed(registry, args.risk_label, args.tool_name)
    except ToolRegistryError as e:
        raise SystemExit(str(e)) from e

    defaults = tool_config.get("defaults", {})
    min_amount = args.min_amount if args.min_amount is not None else float(defaults.get("min_amount", 1000))
    limit = args.limit if args.limit is not None else int(defaults.get("limit", 50))
    template_path = tool_config.get("template", "templates/round_amt.sql")
    template_name = Path(template_path).name

    sql = render_sql(
        template_name=template_name,
        customer_id=args.customer_id,
        transactions_path=str(tx_path),
        min_amount=min_amount,
        limit=limit,
    )

    cols, rows = run_round_amount_query(sql)

    print(f"risk_label={args.risk_label}")
    print(f"customer_id={args.customer_id}")
    print(f"row_count={len(rows)}")
    if len(rows) == 0:
        print("summary=no anomaly")
    else:
        txn_idx = cols.index("txn_id")
        sample_ids = [r[txn_idx] for r in rows[:5]]
        print(f"sample_txn_ids={sample_ids}")
        print("summary=found suspicious round-amount transactions")


if __name__ == "__main__":
    main()
