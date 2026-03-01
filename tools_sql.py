from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

import duckdb
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from langchain_core.tools import tool

ALLOWED_FIELDS = {
    "customer_id",
    "txn_dt",
    "amount",
    "counter_party",
    "txn_type",
    "direction",
    "is_laundering",
    "payment_format",
    "currency",
    "from_bank",
    "to_bank",
}

BANNED_PATTERNS = [
    r"\bselect\b",
    r"\bfrom\b",
    r"\bjoin\b",
    r"\bunion\b",
    r"\bwith\b",
    r"\binsert\b",
    r"\bupdate\b",
    r"\bdelete\b",
    r"\bdrop\b",
    r"\balter\b",
    r"\bcreate\b",
    r";",
    r"--",
    r"/\*",
    r"\*/",
]

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def _render_template(template_name: str, **kwargs: Any) -> str:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES_DIR)),
        undefined=StrictUndefined,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template = env.get_template(template_name)
    return template.render(**kwargs)


def _run_query(sql: str) -> dict[str, Any]:
    conn = duckdb.connect()
    try:
        cur = conn.execute(sql)
        rows = cur.fetchall()
        cols = [d[0] for d in cur.description]
        idx = cols.index("txn_id") if "txn_id" in cols else None
        sample = [str(r[idx]) for r in rows[:5]] if idx is not None else []
        preview: list[dict[str, Any]] = []
        preview_fields = {
            "txn_id",
            "txn_dt",
            "txn_month",
            "period_start",
            "amount",
            "amount_num",
            "counter_party",
            "txn_type",
            "direction",
            "customer_id",
            "txn_count",
            "in_count",
            "out_count",
            "in_volume",
            "out_volume",
            "total_amount",
            "max_amount",
            "burst_bucket_count",
            "burst_txn_count",
            "burst_total_amount",
            "max_bucket_txn_count",
            "max_bucket_total_amount",
        }
        for r in rows[:3]:
            item: dict[str, Any] = {}
            for i, c in enumerate(cols):
                if c in preview_fields:
                    v = r[i]
                    if isinstance(v, (dt.datetime, dt.date)):
                        v = v.isoformat(sep=" ")
                    item[c] = v
            if item:
                preview.append(item)

        return {
            "row_count": len(rows),
            "sample_txn_ids": sample,
            "columns": cols,
            "rows": rows[:20],
            "evidence_preview": preview,
        }
    finally:
        conn.close()


def _result(tool_name: str, args: dict[str, Any], payload: dict[str, Any], error: str | None = None) -> dict[str, Any]:
    summary = f"{tool_name} returned {payload.get('row_count', 0)} rows"
    if tool_name == "tool_round_amount_txn" and payload.get("row_count", 0) > 0:
        summary = (
            f"round-amount hit: integer amount and amount >= {args.get('min_amount', 1000)}"
        )
    if tool_name == "tool_structuring_burst" and payload.get("row_count", 0) > 0:
        summary = (
            "structuring-like burst: high count and cumulative outflow in short windows "
            f"with single txn cap <= {args.get('single_txn_cap')}"
        )
    out = {
        "tool_name": tool_name,
        "args": args,
        "row_count": payload.get("row_count", 0),
        "sample_txn_ids": payload.get("sample_txn_ids", []),
        "summary": summary,
        "evidence_preview": payload.get("evidence_preview", []),
    }
    if error:
        out["error"] = error
    return out


def validate_where_clause(where_clause: str, max_paren_depth: int = 3) -> tuple[bool, str]:
    clause = where_clause.strip()
    if not clause:
        return False, "empty where clause"

    lowered = clause.lower()
    for p in BANNED_PATTERNS:
        if re.search(p, lowered):
            return False, f"contains banned pattern: {p}"

    depth = 0
    max_depth_seen = 0
    for ch in clause:
        if ch == "(":
            depth += 1
            max_depth_seen = max(max_depth_seen, depth)
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False, "unbalanced parentheses"
    if depth != 0:
        return False, "unbalanced parentheses"
    if max_depth_seen > max_paren_depth:
        return False, "parentheses too deep"

    scrubbed = re.sub(r"'[^']*'", "''", clause)
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", scrubbed)
    reserved = {
        "and",
        "or",
        "in",
        "between",
        "like",
        "not",
        "is",
        "null",
        "true",
        "false",
    }
    for t in tokens:
        lt = t.lower()
        if lt in reserved:
            continue
        if t in ALLOWED_FIELDS:
            continue
        # Allow numeric-looking tokens and placeholders
        if re.fullmatch(r"\d+", t):
            continue
        if t.startswith("param_"):
            continue
        return False, f"field/token not allowed: {t}"

    return True, "ok"


@tool
def tool_round_amount_txn(
    customer_id: str,
    transactions_path: str,
    min_amount: float = 1000,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Find round amount transactions for one customer."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "min_amount": min_amount,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("round_amt.sql", **args)
    payload = _run_query(sql)
    return _result("tool_round_amount_txn", args, payload)


@tool
def tool_time_window_txn(
    customer_id: str,
    transactions_path: str,
    window_days: int = 7,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Query transactions in a customer-relative recent time window."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "window_days": window_days,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("time_window.sql", **args)
    payload = _run_query(sql)
    return _result("tool_time_window_txn", args, payload)


@tool
def tool_structuring_burst(
    customer_id: str,
    transactions_path: str,
    window_minutes: int = 60,
    min_txn_count: int = 4,
    min_total_amount: float = 20000,
    single_txn_cap: float = 10000,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Find structuring-like bursts across full history (not based on current time)."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "window_minutes": window_minutes,
        "min_txn_count": min_txn_count,
        "min_total_amount": min_total_amount,
        "single_txn_cap": single_txn_cap,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("structuring_burst.sql", **args)
    payload = _run_query(sql)
    return _result("tool_structuring_burst", args, payload)


@tool
def tool_counterparty_txn(
    customer_id: str,
    transactions_path: str,
    counter_party: str,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Query transactions between customer and one counterparty."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "counter_party": counter_party,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("counterparty.sql", **args)
    payload = _run_query(sql)
    return _result("tool_counterparty_txn", args, payload)


@tool
def tool_high_value_txn(
    customer_id: str,
    transactions_path: str,
    min_amount: float = 10000,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Query high-value transactions for one customer."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "min_amount": min_amount,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("high_value.sql", **args)
    payload = _run_query(sql)
    return _result("tool_high_value_txn", args, payload)


@tool
def tool_sql_query_freeform(
    customer_id: str,
    transactions_path: str,
    where_clause: str,
    limit: int = 100,
) -> dict[str, Any]:
    """Run constrained single-table SQL where-clause query."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "where_clause": where_clause,
        "limit": limit,
    }

    ok, reason = validate_where_clause(where_clause)
    if not ok:
        return {
            "tool_name": "tool_sql_query_freeform",
            "args": args,
            "row_count": 0,
            "sample_txn_ids": [],
            "summary": "freeform sql blocked",
            "error": reason,
        }

    csv_path = Path(transactions_path)
    safe_customer_id = customer_id.replace("'", "''")
    sql = f"""
SELECT
  txn_id,
  customer_id,
  txn_dt,
  amount,
  counter_party,
  txn_type,
  direction,
  is_laundering
FROM read_csv(
  '{csv_path}',
  header=true,
  delim=',',
  strict_mode=false,
  ignore_errors=true,
  null_padding=true
) AS t
WHERE t.customer_id = '{safe_customer_id}'
  AND ({where_clause})
LIMIT {int(limit)}
"""
    payload = _run_query(sql)
    return _result("tool_sql_query_freeform", args, payload)


@tool
def tool_frequency_summary(
    customer_id: str,
    transactions_path: str,
    bucket: str = "day",
    limit: int = 30,
) -> dict[str, Any]:
    """Aggregate transaction frequency by day/week/month."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "bucket": bucket,
        "limit": limit,
    }
    sql = _render_template("frequency_summary.sql", **args)
    payload = _run_query(sql)
    return _result("tool_frequency_summary", args, payload)


@tool
def tool_daily_agg(
    customer_id: str,
    transactions_path: str,
    limit: int = 30,
) -> dict[str, Any]:
    """Daily aggregate for counts/volumes with in/out split."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "limit": limit,
    }
    sql = _render_template("daily_agg.sql", **args)
    payload = _run_query(sql)
    return _result("tool_daily_agg", args, payload)


@tool
def tool_in_out_ratio(
    customer_id: str,
    transactions_path: str,
) -> dict[str, Any]:
    """Summarize overall in/out counts and volumes."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
    }
    sql = _render_template("in_out_ratio.sql", **args)
    payload = _run_query(sql)
    return _result("tool_in_out_ratio", args, payload)


@tool
def tool_top_counterparty(
    customer_id: str,
    transactions_path: str,
    top_n: int = 10,
) -> dict[str, Any]:
    """Top counterparties by count and total amount."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "top_n": top_n,
    }
    sql = _render_template("top_counterparty.sql", **args)
    payload = _run_query(sql)
    return _result("tool_top_counterparty", args, payload)


@tool
def tool_recent_spike(
    customer_id: str,
    transactions_path: str,
    spike_multiplier: float = 3.0,
    limit: int = 50,
) -> dict[str, Any]:
    """Find transactions on days whose volume spikes vs customer baseline."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "spike_multiplier": spike_multiplier,
        "limit": limit,
    }
    sql = _render_template("recent_spike.sql", **args)
    payload = _run_query(sql)
    return _result("tool_recent_spike", args, payload)


@tool
def tool_linked_pattern(
    customer_id: str,
    transactions_path: str,
    min_repeat: int = 3,
    tolerance_ratio: float = 0.02,
    limit: int = 50,
    target_month: str = "",
) -> dict[str, Any]:
    """Find repeated amount+counterparty linked transaction patterns."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "min_repeat": min_repeat,
        "tolerance_ratio": tolerance_ratio,
        "limit": limit,
        "target_month": target_month,
    }
    sql = _render_template("linked_pattern.sql", **args)
    payload = _run_query(sql)
    return _result("tool_linked_pattern", args, payload)


@tool
def tool_monthly_in_out_summary(
    customer_id: str,
    transactions_path: str,
    limit: int = 12,
) -> dict[str, Any]:
    """Monthly in/out profile aggregation for long-horizon investigation."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "limit": limit,
    }
    sql = _render_template("monthly_in_out_summary.sql", **args)
    payload = _run_query(sql)
    return _result("tool_monthly_in_out_summary", args, payload)


@tool
def tool_monthly_burst_summary(
    customer_id: str,
    transactions_path: str,
    window_minutes: int = 1440,
    min_txn_count: int = 6,
    min_total_amount: float = 50000,
    single_txn_cap: float = 10000,
    limit: int = 12,
) -> dict[str, Any]:
    """Monthly summary of structuring-like burst buckets."""
    args = {
        "customer_id": customer_id,
        "transactions_path": transactions_path,
        "window_minutes": window_minutes,
        "min_txn_count": min_txn_count,
        "min_total_amount": min_total_amount,
        "single_txn_cap": single_txn_cap,
        "limit": limit,
    }
    sql = _render_template("monthly_burst_summary.sql", **args)
    payload = _run_query(sql)
    return _result("tool_monthly_burst_summary", args, payload)


TOOL_MAP = {
    "tool_round_amount_txn": tool_round_amount_txn,
    "tool_time_window_txn": tool_time_window_txn,
    "tool_structuring_burst": tool_structuring_burst,
    "tool_counterparty_txn": tool_counterparty_txn,
    "tool_high_value_txn": tool_high_value_txn,
    "tool_sql_query_freeform": tool_sql_query_freeform,
    "tool_frequency_summary": tool_frequency_summary,
    "tool_daily_agg": tool_daily_agg,
    "tool_in_out_ratio": tool_in_out_ratio,
    "tool_top_counterparty": tool_top_counterparty,
    "tool_recent_spike": tool_recent_spike,
    "tool_linked_pattern": tool_linked_pattern,
    "tool_monthly_in_out_summary": tool_monthly_in_out_summary,
    "tool_monthly_burst_summary": tool_monthly_burst_summary,
}
