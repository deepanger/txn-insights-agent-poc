from __future__ import annotations

import json
import os
from typing import Any

from anthropic import Anthropic
from dotenv import load_dotenv

DEFAULT_MODEL = "claude-3-5-sonnet-20241022"


class LLMConfigError(Exception):
    pass


def load_env(env_file: str = ".env") -> None:
    load_dotenv(env_file, override=False)


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("model response does not contain JSON object")
    return json.loads(text[start : end + 1])


def _get_client() -> Anthropic:
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise LLMConfigError("missing ANTHROPIC_API_KEY (set in .env)")

    base_url = os.getenv("ANTHROPIC_BASE_URL")
    if base_url:
        return Anthropic(api_key=api_key, base_url=base_url)
    return Anthropic(api_key=api_key)


def plan_next_action_with_claude(
    *,
    risk_label: str,
    customer_id: str,
    allowed_tools: list[str],
    tool_observations: list[dict[str, Any]],
    iteration: int,
    model: str | None = None,
    env_file: str = ".env",
) -> dict[str, Any]:
    load_env(env_file)
    client = _get_client()
    model_name = model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL

    system_prompt = (
        "You are an AML ReAct planner. "
        "Return strict JSON only without markdown. "
        "Schema: either tool_call or finalize."
    )

    user_prompt = f"""
Return one JSON object in one of these forms:
1) {{"action":"tool_call","tool_name":"...","arguments":{{...}}}}
2) {{"action":"finalize","satisfied":true/false,"reason":"..."}}

Constraints:
- tool_name must be one of: {allowed_tools}
- Keep arguments safe and simple

Context:
- risk_label: {risk_label}
- customer_id: {customer_id}
- iteration: {iteration}
- prior_observations: {tool_observations[-3:]}
""".strip()

    resp = client.messages.create(
        model=model_name,
        max_tokens=500,
        temperature=0,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    text_chunks: list[str] = []
    for block in resp.content:
        if getattr(block, "type", "") == "text":
            text_chunks.append(block.text)
    raw_text = "\n".join(text_chunks)
    action = _extract_json(raw_text)

    if action.get("action") not in {"tool_call", "finalize"}:
        raise ValueError("invalid planner response: unknown action")
    if action["action"] == "tool_call":
        if action.get("tool_name") not in allowed_tools:
            raise ValueError("invalid planner response: tool not allowed")
        if not isinstance(action.get("arguments", {}), dict):
            raise ValueError("invalid planner response: arguments must be object")
    return action


def plan_next_action_mock(allowed_tools: list[str], customer_id: str, transactions_path: str) -> dict[str, Any]:
    tool_name = allowed_tools[0] if allowed_tools else "tool_round_amount_txn"
    return {
        "action": "tool_call",
        "tool_name": tool_name,
        "arguments": {
            "customer_id": customer_id,
            "transactions_path": transactions_path,
            "min_amount": 1000,
            "limit": 50,
        },
    }


def fallback_finalize(reason: str) -> dict[str, Any]:
    return {
        "action": "finalize",
        "satisfied": False,
        "reason": reason,
    }


def summarize_report_with_claude(
    *,
    customer_id: str,
    risk_label: str,
    tool_observations: list[dict[str, Any]],
    candidate_txn_ids: list[str],
    transcript: list[dict[str, Any]],
    model: str | None = None,
    env_file: str = ".env",
) -> str:
    load_env(env_file)
    client = _get_client()
    model_name = model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL

    system_prompt = (
        "You are an AML investigation assistant. "
        "Write a concise human-readable report. "
        "Only cite txn_id from provided candidate_txn_ids."
    )
    user_prompt = f"""
Generate a report with sections:
1) Investigation Scope
2) Key Findings
3) Evidence (must include real txn_id)
4) Conclusion

Context:
- customer_id: {customer_id}
- risk_label: {risk_label}
- candidate_txn_ids: {candidate_txn_ids}
- tool_observations: {tool_observations}
- transcript: {transcript[-12:]}

Rules:
- If no suspicious evidence, state no anomaly.
- Do not invent txn_id outside candidate_txn_ids.
""".strip()

    resp = client.messages.create(
        model=model_name,
        max_tokens=900,
        temperature=0,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )
    text_chunks: list[str] = []
    for block in resp.content:
        if getattr(block, "type", "") == "text":
            text_chunks.append(block.text)
    return "\n".join(text_chunks).strip()


def summarize_report_mock(
    *,
    customer_id: str,
    risk_label: str,
    tool_observations: list[dict[str, Any]],
    candidate_txn_ids: list[str],
) -> str:
    total_rows = sum(int(o.get("row_count", 0)) for o in tool_observations)
    if total_rows == 0:
        return (
            f"Investigation Scope: customer={customer_id}, risk_label={risk_label}\n"
            "Key Findings: no suspicious evidence found across tool calls.\n"
            "Evidence: none.\n"
            "Conclusion: no anomaly."
        )
    cited = candidate_txn_ids[:5]
    return (
        f"Investigation Scope: customer={customer_id}, risk_label={risk_label}\n"
        f"Key Findings: suspicious signals detected in {len(tool_observations)} tool calls.\n"
        f"Evidence: cited txn_id={cited}\n"
        "Conclusion: escalate for analyst review."
    )
