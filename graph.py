from __future__ import annotations

import csv
import ast
import json
import logging
from pathlib import Path
from typing import Any

import duckdb
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from llm_utils import (
    LLMConfigError,
    fallback_finalize,
    plan_next_action_mock,
    plan_next_action_with_llm,
    summarize_report_mock,
    summarize_report_with_llm,
)
from risk_labels import get_risk_label_spec
from state import InvestigationState
from tool_registry import (
    ToolRegistryError,
    get_allowed_tools,
    get_tool_config,
    load_registry,
    validate_tool_args,
)
from tools_sql import TOOL_MAP

logger = logging.getLogger(__name__)


def _iso_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat(sep=" ")
    return str(value)


def _float_or_none(value: Any, ndigits: int = 6) -> float | None:
    if value is None:
        return None
    try:
        return round(float(value), ndigits)
    except Exception:
        return None


def _load_customer_profile(kyc_path: str, customer_id: str) -> dict[str, Any]:
    p = Path(kyc_path)
    if not p.exists():
        return {"customer_id": customer_id, "profile_status": "missing_kyc_file"}

    with p.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if str(row.get("customer_id", "")).strip() == customer_id:
                return dict(row)
    return {"customer_id": customer_id, "profile_status": "not_found_in_kyc"}


def _risk_label_guidance(risk_label: str) -> str:
    spec = get_risk_label_spec(risk_label)
    return str(spec.get("investigation_objective", "Focus on tools aligned with the provided risk label."))


def _tool_strategy_hints(registry: dict[str, Any], allowed_tools: list[str]) -> dict[str, Any]:
    tools = registry.get("tools", {})
    hints: dict[str, Any] = {}
    for tool_name in allowed_tools:
        cfg = tools.get(tool_name, {})
        hints[tool_name] = {
            "defaults": cfg.get("defaults", {}),
            "expansion_guidance": cfg.get("expansion_guidance", ""),
            "priority": cfg.get("investigation_priority", 50),
        }
    return hints


def _coverage_count(risk_label_definition: dict[str, Any], observations: list[dict[str, Any]]) -> int:
    groups = risk_label_definition.get("coverage_tool_groups", [])
    if not groups:
        return 0
    used = {str(o.get("tool_name", "")) for o in observations}
    covered = 0
    for group in groups:
        if any(tool in used for tool in group):
            covered += 1
    return covered


def _can_finalize(state: InvestigationState) -> tuple[bool, str]:
    observations = state.get("tool_observations", [])
    label_def = state.get("risk_label_definition", {})
    min_iterations = int(label_def.get("min_iterations_before_finalize", 2))
    min_coverage = int(label_def.get("min_coverage_groups_before_finalize", 2))
    cur = int(state.get("iteration", 0))
    max_it = int(state.get("max_iterations", 3))
    if cur >= max_it:
        return True, "max iterations reached"
    if cur < min_iterations:
        return False, f"need at least {min_iterations} iterations before finalize"
    coverage = _coverage_count(label_def, observations)
    if coverage < min_coverage:
        return False, f"need at least {min_coverage} evidence families, current={coverage}"
    return True, "coverage satisfied"


def _fallback_exploration_action(state: InvestigationState) -> dict[str, Any]:
    used = [str(o.get("tool_name", "")) for o in state.get("tool_observations", [])]
    unused = [t for t in state.get("allowed_tools", []) if t not in used]
    pick = (unused[0] if unused else (state.get("allowed_tools", ["tool_round_amount_txn"])[0]))
    return {
        "action": "tool_call",
        "tool_name": pick,
        "arguments": {
            "customer_id": state["customer_id"],
            "transactions_path": state["transactions_path"],
        },
    }


def _build_txn_profile(transactions_path: str, customer_id: str) -> dict[str, Any]:
    sql_stats = f"""
WITH base AS (
  SELECT *
  FROM read_csv(
    '{transactions_path}',
    header=true,
    delim=',',
    strict_mode=false,
    ignore_errors=true,
    null_padding=true
  ) t
  WHERE t.customer_id = '{customer_id}'
),
typed AS (
  SELECT
    COALESCE(
      TRY_CAST(txn_dt AS TIMESTAMP),
      TRY_STRPTIME(CAST(txn_dt AS VARCHAR), '%Y/%m/%d %H:%M')
    ) AS txn_ts,
    TRY_CAST(amount AS DOUBLE) AS amount_num,
    counter_party,
    direction,
    txn_type
  FROM base
),
anchor AS (
  SELECT MAX(txn_ts) AS max_ts
  FROM typed
),
daily AS (
  SELECT DATE_TRUNC('day', txn_ts) AS txn_day, SUM(amount_num) AS day_total
  FROM typed
  WHERE txn_ts IS NOT NULL
  GROUP BY DATE_TRUNC('day', txn_ts)
)
SELECT
  COUNT(*) AS txn_count,
  MIN(txn_ts) AS txn_time_start,
  MAX(txn_ts) AS txn_time_end,
  MIN(amount_num) AS amount_min,
  MAX(amount_num) AS amount_max,
  AVG(amount_num) AS amount_avg,
  MEDIAN(amount_num) AS amount_median,
  STDDEV_POP(amount_num) AS amount_stddev,
  SUM(CASE WHEN direction='in' THEN 1 ELSE 0 END) AS in_count,
  SUM(CASE WHEN direction='out' THEN 1 ELSE 0 END) AS out_count,
  SUM(CASE WHEN direction='in' THEN amount_num ELSE 0 END) AS in_volume,
  SUM(CASE WHEN direction='out' THEN amount_num ELSE 0 END) AS out_volume,
  COUNT(DISTINCT counter_party) AS unique_counterparties,
  AVG(CASE WHEN amount_num = FLOOR(amount_num) THEN 1.0 ELSE 0.0 END) AS round_amount_ratio,
  SUM(CASE WHEN txn_ts >= a.max_ts - INTERVAL '7 days' THEN 1 ELSE 0 END) AS recent_7d_txn_count,
  SUM(CASE WHEN txn_ts >= a.max_ts - INTERVAL '7 days' THEN amount_num ELSE 0 END) AS recent_7d_total_amount,
  SUM(CASE WHEN txn_ts >= a.max_ts - INTERVAL '30 days' THEN 1 ELSE 0 END) AS recent_30d_txn_count,
  SUM(CASE WHEN txn_ts >= a.max_ts - INTERVAL '30 days' THEN amount_num ELSE 0 END) AS recent_30d_total_amount,
  (SELECT MAX(day_total) FROM daily) AS max_daily_amount,
  (
    SELECT AVG(day_total)
    FROM daily d
    CROSS JOIN anchor aa
    WHERE d.txn_day >= DATE_TRUNC('day', aa.max_ts) - INTERVAL '7 days'
  ) AS recent_7d_daily_avg,
  (
    SELECT AVG(day_total)
    FROM daily d
    CROSS JOIN anchor aa
    WHERE d.txn_day < DATE_TRUNC('day', aa.max_ts) - INTERVAL '7 days'
  ) AS history_daily_avg
FROM typed
CROSS JOIN anchor a;
"""

    sql_top_cp = f"""
SELECT counter_party, COUNT(*) AS txn_count, SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount
FROM read_csv(
  '{transactions_path}',
  header=true,
  delim=',',
  strict_mode=false,
  ignore_errors=true,
  null_padding=true
) t
WHERE t.customer_id = '{customer_id}'
GROUP BY counter_party
ORDER BY txn_count DESC, total_amount DESC
LIMIT 5;
"""

    sql_top_type = f"""
SELECT txn_type, COUNT(*) AS txn_count, SUM(TRY_CAST(amount AS DOUBLE)) AS total_amount
FROM read_csv(
  '{transactions_path}',
  header=true,
  delim=',',
  strict_mode=false,
  ignore_errors=true,
  null_padding=true
) t
WHERE t.customer_id = '{customer_id}'
GROUP BY txn_type
ORDER BY txn_count DESC, total_amount DESC
LIMIT 5;
"""

    conn = duckdb.connect()
    try:
        stats_row = conn.execute(sql_stats).fetchone()
        stats_cols = [d[0] for d in conn.description]
        stats = dict(zip(stats_cols, stats_row, strict=False))

        cp_rows = conn.execute(sql_top_cp).fetchall()
        cp_cols = [d[0] for d in conn.description]
        top_counterparties = [dict(zip(cp_cols, r, strict=False)) for r in cp_rows]

        type_rows = conn.execute(sql_top_type).fetchall()
        type_cols = [d[0] for d in conn.description]
        top_txn_types = [dict(zip(type_cols, r, strict=False)) for r in type_rows]
    finally:
        conn.close()

    profile = {
        "txn_count": int(stats.get("txn_count") or 0),
        "txn_time_start": _iso_or_none(stats.get("txn_time_start")),
        "txn_time_end": _iso_or_none(stats.get("txn_time_end")),
        "amount_min": _float_or_none(stats.get("amount_min")),
        "amount_max": _float_or_none(stats.get("amount_max")),
        "amount_avg": _float_or_none(stats.get("amount_avg")),
        "amount_median": _float_or_none(stats.get("amount_median")),
        "amount_stddev": _float_or_none(stats.get("amount_stddev")),
        "in_count": int(stats.get("in_count") or 0),
        "out_count": int(stats.get("out_count") or 0),
        "in_volume": _float_or_none(stats.get("in_volume")),
        "out_volume": _float_or_none(stats.get("out_volume")),
        "unique_counterparties": int(stats.get("unique_counterparties") or 0),
        "round_amount_ratio": _float_or_none(stats.get("round_amount_ratio")),
        "recent_7d_txn_count": int(stats.get("recent_7d_txn_count") or 0),
        "recent_7d_total_amount": _float_or_none(stats.get("recent_7d_total_amount")),
        "recent_30d_txn_count": int(stats.get("recent_30d_txn_count") or 0),
        "recent_30d_total_amount": _float_or_none(stats.get("recent_30d_total_amount")),
        "max_daily_amount": _float_or_none(stats.get("max_daily_amount")),
        "recent_7d_daily_avg": _float_or_none(stats.get("recent_7d_daily_avg")),
        "history_daily_avg": _float_or_none(stats.get("history_daily_avg")),
    }
    in_count = profile["in_count"] or 0
    out_count = profile["out_count"] or 0
    in_volume = profile["in_volume"] or 0.0
    out_volume = profile["out_volume"] or 0.0
    profile["out_in_count_ratio"] = None if in_count == 0 else round(out_count / in_count, 6)
    profile["out_in_volume_ratio"] = None if in_volume == 0 else round(out_volume / in_volume, 6)
    history_daily_avg = profile["history_daily_avg"] or 0.0
    recent_7d_daily_avg = profile["recent_7d_daily_avg"] or 0.0
    profile["baseline_deviation_recent7_vs_history"] = (
        None if history_daily_avg == 0 else round(recent_7d_daily_avg / history_daily_avg, 6)
    )
    profile["top_counterparties"] = top_counterparties
    profile["top_txn_types"] = top_txn_types
    if top_counterparties:
        top1 = top_counterparties[0].get("txn_count") or 0
        total = profile["txn_count"] or 0
        profile["top1_counterparty_ratio"] = None if total == 0 else round(float(top1) / float(total), 6)
    else:
        profile["top1_counterparty_ratio"] = None
    return profile


def _init_context_node(state: InvestigationState) -> InvestigationState:
    logger.info(
        "init_context start customer_id=%s risk_label=%s",
        state.get("customer_id"),
        state.get("risk_label"),
    )
    tx_path = Path(state["transactions_path"])
    if not tx_path.exists():
        raise ValueError(f"transactions file not found: {tx_path}")

    registry = load_registry(state["registry_path"])
    allowed_tools = get_allowed_tools(registry, state["risk_label"])
    customer_profile = _load_customer_profile(state.get("kyc_path", "data/poc_kyc.csv"), state["customer_id"])
    txn_profile = _build_txn_profile(state["transactions_path"], state["customer_id"])
    guidance = _risk_label_guidance(state["risk_label"])
    label_def = get_risk_label_spec(state["risk_label"])
    strategy_hints = _tool_strategy_hints(registry, allowed_tools)
    logger.info(
        "init_context ready allowed_tools=%d txn_count=%s",
        len(allowed_tools),
        txn_profile.get("txn_count"),
    )

    return {
        "allowed_tools": allowed_tools,
        "customer_profile": customer_profile,
        "txn_profile": txn_profile,
        "risk_label_guidance": guidance,
        "risk_label_definition": label_def,
        "tool_strategy_hints": strategy_hints,
        "planning_feedback": "Start with monthly aggregate tools, then drill down suspicious months.",
        "messages": [
            SystemMessage(content="You are an AML ReAct agent. Use tools or finalize."),
            HumanMessage(
                content=(
                    f"Investigate customer={state['customer_id']} risk_label={state['risk_label']}.\n"
                    f"customer_profile={customer_profile}\n"
                    f"txn_profile={txn_profile}\n"
                    f"risk_label_guidance={guidance}\n"
                    f"risk_label_definition={label_def}"
                )
            ),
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

    use_llm = bool(state.get("use_llm", False))
    logger.info(
        "agent iteration=%s use_llm=%s",
        state.get("iteration", 0),
        use_llm,
    )
    try:
        if use_llm:
            action = plan_next_action_with_llm(
                risk_label=state["risk_label"],
                customer_id=state["customer_id"],
                customer_profile=state.get("customer_profile", {}),
                txn_profile=state.get("txn_profile", {}),
                risk_label_guidance=state.get("risk_label_guidance", ""),
                risk_label_definition=state.get("risk_label_definition", {}),
                tool_strategy_hints=state.get("tool_strategy_hints", {}),
                planning_feedback=state.get("planning_feedback", ""),
                allowed_tools=state.get("allowed_tools", []),
                tool_observations=state.get("tool_observations", []),
                iteration=state.get("iteration", 0),
                model=state.get("llm_model"),
                env_file=state.get("env_file", ".env"),
            )
            planner_source = "llm"
        else:
            action = plan_next_action_mock(
                allowed_tools=state.get("allowed_tools", []),
                customer_id=state["customer_id"],
                transactions_path=state["transactions_path"],
                risk_label=state["risk_label"],
                iteration=state.get("iteration", 0),
                risk_label_definition=state.get("risk_label_definition", {}),
            )
            planner_source = "mock"
    except (LLMConfigError, ValueError, Exception) as e:
        logger.exception("agent planner failed use_llm=%s error=%s", use_llm, e)
        if use_llm:
            return {
                "done": True,
                "stop_reason": "llm_planner_error",
                "last_error": str(e),
                "planner_source": "llm_error",
                "planner_action": fallback_finalize(str(e)),
                "messages": [AIMessage(content=json.dumps(fallback_finalize(str(e))))],
            }
        action = plan_next_action_mock(
            allowed_tools=state.get("allowed_tools", []),
            customer_id=state["customer_id"],
            transactions_path=state["transactions_path"],
            risk_label=state["risk_label"],
            iteration=state.get("iteration", 0),
            risk_label_definition=state.get("risk_label_definition", {}),
        )
        planner_source = "mock_fallback"

    logger.info(
        "agent planner_source=%s action=%s tool=%s",
        planner_source,
        action.get("action"),
        action.get("tool_name"),
    )

    if action.get("action") == "finalize":
        if bool(action.get("satisfied", False)):
            logger.info("agent finalize accepted reason=%s", action.get("reason", "satisfied=true"))
            return {
                "done": True,
                "stop_reason": action.get("reason", "satisfied=true"),
                "planner_source": planner_source,
                "planner_action": action,
                "planning_feedback": "Finalize accepted by satisfied=true.",
                "messages": [AIMessage(content=json.dumps(action))],
            }
        else:
            allowed, why = _can_finalize(state)
            if not allowed:
                action = _fallback_exploration_action(state)
                planner_source = f"{planner_source}_finalize_overridden"
                logger.info("agent finalize overridden reason=%s", why)
                feedback = (
                    f"Finalize rejected by controller: {why}. "
                    "Run another tool call with changed scope/parameters."
                )
            else:
                final = fallback_finalize(action.get("reason", "planner finalized"))
                logger.info("agent finalize accepted by controller reason=%s", final["reason"])
                return {
                    "done": True,
                    "stop_reason": final["reason"],
                    "planner_source": planner_source,
                    "planner_action": action,
                    "planning_feedback": "Finalize accepted.",
                    "messages": [AIMessage(content=json.dumps(final))],
                }
    else:
        feedback = state.get("planning_feedback", "")

    tool_name = action.get("tool_name")
    arguments = action.get("arguments", {})
    if tool_name not in state.get("allowed_tools", []):
        logger.warning("agent tool not allowed tool=%s", tool_name)
        return {
            "done": True,
            "stop_reason": f"tool not allowed: {tool_name}",
            "last_error": f"tool not allowed: {tool_name}",
            "planner_source": planner_source,
            "planner_action": action,
            "messages": [AIMessage(content=json.dumps(fallback_finalize("tool not allowed")))],
        }

    try:
        registry = load_registry(state["registry_path"])
        cfg = get_tool_config(registry, tool_name)
        merged_args = dict(cfg.get("defaults", {}))
        merged_args.update(arguments)
        merged_args["customer_id"] = state["customer_id"]
        merged_args["transactions_path"] = state["transactions_path"]

        if tool_name == "tool_counterparty_txn" and not str(merged_args.get("counter_party", "")).strip():
            top_cps = state.get("txn_profile", {}).get("top_counterparties", [])
            if top_cps:
                merged_args["counter_party"] = top_cps[0].get("counter_party", "")

        if cfg.get("kind") == "free_sql" and not bool(state.get("allow_free_sql", False)):
            logger.warning("agent free_sql disabled tool=%s", tool_name)
            return {
                "done": True,
                "stop_reason": "free_sql disabled",
                "last_error": "free_sql disabled",
                "planner_source": planner_source,
                "planner_action": action,
                "messages": [AIMessage(content=json.dumps(fallback_finalize("free_sql disabled")))],
            }

        ok, reason = validate_tool_args(cfg, merged_args)
        if not ok:
            logger.warning("agent bad tool args tool=%s reason=%s", tool_name, reason)
            return {
                "done": True,
                "stop_reason": f"bad tool args: {reason}",
                "last_error": reason,
                "planner_source": planner_source,
                "planner_action": action,
                "messages": [AIMessage(content=json.dumps(fallback_finalize(reason)))],
            }
    except ToolRegistryError as e:
        logger.exception("agent tool registry error=%s", e)
        return {
            "done": True,
            "stop_reason": str(e),
            "last_error": str(e),
            "planner_source": planner_source,
            "planner_action": action,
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
    logger.info(
        "agent dispatch tool=%s iteration=%s",
        tool_name,
        state.get("iteration", 0) + 1,
    )
    logger.debug("agent tool args tool=%s args=%s", tool_name, merged_args)
    return {
        "messages": [ai_msg],
        "planner_source": planner_source,
        "planner_action": action,
        "planning_feedback": feedback,
    }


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
        try:
            payload = ast.literal_eval(text)
            if not isinstance(payload, dict):
                raise ValueError("non-dict tool payload")
        except Exception:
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
        "evidence_preview": payload.get("evidence_preview", []),
    }
    if "error" in payload:
        obs["error"] = payload["error"]

    merged = list(state.get("tool_observations", []))
    merged.append(obs)

    all_ids = []
    for item in merged:
        all_ids.extend(item.get("sample_txn_ids", []))
    dedup_ids = list(dict.fromkeys(all_ids))
    logger.info(
        "observe iteration=%s tool=%s row_count=%s sample_txn_ids=%s",
        obs["iteration"],
        obs["tool_name"],
        obs["row_count"],
        obs["sample_txn_ids"][:5],
    )

    return {
        "tool_observations": merged,
        "iteration": state.get("iteration", 0) + 1,
        "final_txn_ids": dedup_ids[:20],
    }


def _decide_node(state: InvestigationState) -> InvestigationState:
    if state.get("done"):
        return {}

    max_it = int(state.get("max_iterations", 3))
    cur = int(state.get("iteration", 0))
    if cur >= max_it:
        logger.info("decide stop max_iterations=%s", max_it)
        return {"done": True, "stop_reason": f"max_iterations={max_it}"}

    observations = state.get("tool_observations", [])
    min_before_empty_stop = int(state.get("risk_label_definition", {}).get("min_iterations_before_no_result_stop", 1))
    label_def = state.get("risk_label_definition", {})
    min_cov = int(label_def.get("min_coverage_groups_before_no_result_stop", 2))
    coverage = _coverage_count(label_def, observations)

    feedback = "Continue investigation."
    if len(observations) >= 2:
        prev = observations[-2]
        last = observations[-1]
        if (
            prev.get("tool_name") == last.get("tool_name")
            and prev.get("row_count") == last.get("row_count")
            and prev.get("sample_txn_ids", []) == last.get("sample_txn_ids", [])
        ):
            return {
                "planning_feedback": (
                    "Last two observations are identical. Do not repeat same tool+args; "
                    "switch tool or broaden parameters."
                )
            }

    zero_streak = 0
    for obs in reversed(observations):
        if int(obs.get("row_count", 0)) == 0:
            zero_streak += 1
            continue
        break

    if observations and observations[-1].get("row_count", 0) == 0:
        feedback = (
            "Latest tool returned 0 rows. Next step must widen parameters or switch tool family "
            "to cross-validate with counterparties/high-value patterns."
        )

    if (
        observations
        and cur >= min_before_empty_stop
        and zero_streak >= 2
        and coverage >= min_cov
    ):
        logger.info(
            "decide stop no useful results cur=%s zero_streak=%s coverage=%s",
            cur,
            zero_streak,
            coverage,
        )
        return {"done": True, "stop_reason": "no useful results after cross-validation", "planning_feedback": feedback}

    logger.info(
        "decide continue cur=%s coverage=%s zero_streak=%s feedback=%s",
        cur,
        coverage,
        zero_streak,
        feedback,
    )
    return {"planning_feedback": feedback}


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
            report = summarize_report_with_llm(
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
    logger.info(
        "summary generated observations=%s total_rows=%s final_summary=%s",
        len(observations),
        total,
        final_summary,
    )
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
    logger.info(
        "investigation start customer_id=%s risk_label=%s max_iterations=%s use_llm=%s",
        initial_state.get("customer_id"),
        initial_state.get("risk_label"),
        initial_state.get("max_iterations", 3),
        initial_state.get("use_llm", False),
    )
    app = build_graph()
    out = app.invoke(initial_state)
    logger.info(
        "investigation end customer_id=%s risk_label=%s iterations=%s stop_reason=%s",
        out.get("customer_id"),
        out.get("risk_label"),
        out.get("iteration", 0),
        out.get("stop_reason", ""),
    )
    return out
