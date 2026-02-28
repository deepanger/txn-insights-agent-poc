from __future__ import annotations

import json
import os
from typing import Any, Literal

from dotenv import load_dotenv
from google import genai
from langchain_core.output_parsers import JsonOutputParser
from pydantic import BaseModel, Field

from prompts import PLANNER_PROMPT, SUMMARY_PROMPT

DEFAULT_MODEL = "gemini-2.5-flash"


class LLMConfigError(Exception):
    pass


class PlannerActionSchema(BaseModel):
    action: Literal["tool_call", "finalize"] = Field(...)
    tool_name: str | None = Field(default=None)
    arguments: dict[str, Any] = Field(default_factory=dict)
    satisfied: bool | None = Field(default=None)
    reason: str | None = Field(default=None)


PLANNER_PARSER = JsonOutputParser(pydantic_object=PlannerActionSchema)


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


def _get_client() -> genai.Client:
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise LLMConfigError("missing GEMINI_API_KEY or GOOGLE_API_KEY (set in .env)")
    base_url = os.getenv("GEMINI_BASE_URL")
    # Explicit proxy support: prefer GEMINI_PROXY, fallback to common proxy env vars.
    proxy = (
        os.getenv("GEMINI_PROXY")
        or os.getenv("HTTPS_PROXY")
        or os.getenv("HTTP_PROXY")
        or os.getenv("ALL_PROXY")
    )
    http_options: dict[str, Any] = {}
    if base_url:
        http_options["base_url"] = base_url
    if proxy:
        http_options["client_args"] = {"proxy": proxy}
        http_options["async_client_args"] = {"proxy": proxy}
    if http_options:
        return genai.Client(api_key=api_key, http_options=http_options)
    return genai.Client(api_key=api_key)


def _extract_text_from_response(resp: Any) -> str:
    text = getattr(resp, "text", None)
    if text and str(text).strip():
        return str(text).strip()

    chunks: list[str] = []
    for c in getattr(resp, "candidates", []) or []:
        content = getattr(c, "content", None)
        parts = getattr(content, "parts", None) if content else None
        for p in parts or []:
            t = getattr(p, "text", None)
            if t:
                chunks.append(str(t))
    out = "\n".join(chunks).strip()
    if not out:
        raise ValueError(f"gemini response missing text: {resp}")
    return out


def _gemini_generate_text(
    *,
    system_prompt: str,
    user_prompt: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    client = _get_client()
    prompt = (
        "[System Instructions]\n"
        f"{system_prompt}\n\n"
        "[User Request]\n"
        f"{user_prompt}"
    )
    try:
        resp = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config={
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
            },
        )
    except Exception as e:
        raise ValueError(f"gemini request failed: {e}") from e
    return _extract_text_from_response(resp)


def plan_next_action_with_llm(
    *,
    risk_label: str,
    customer_id: str,
    customer_profile: dict[str, Any],
    txn_profile: dict[str, Any],
    risk_label_guidance: str,
    risk_label_definition: dict[str, Any],
    tool_strategy_hints: dict[str, Any],
    planning_feedback: str,
    allowed_tools: list[str],
    tool_observations: list[dict[str, Any]],
    iteration: int,
    model: str | None = None,
    env_file: str = ".env",
) -> dict[str, Any]:
    load_env(env_file)
    model_name = model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL

    rendered = PLANNER_PROMPT.format_messages(
        risk_label=risk_label,
        customer_id=customer_id,
        customer_profile=customer_profile,
        txn_profile=txn_profile,
        risk_label_guidance=risk_label_guidance,
        risk_label_definition=risk_label_definition,
        tool_strategy_hints=tool_strategy_hints,
        planner_feedback=planning_feedback,
        allowed_tools=allowed_tools,
        iteration=iteration,
        prior_observations=tool_observations[-3:],
        format_instructions=PLANNER_PARSER.get_format_instructions(),
    )
    system_prompt = rendered[0].content
    user_prompt = rendered[1].content

    raw_text = _gemini_generate_text(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model_name=model_name,
        max_output_tokens=500,
        temperature=0,
    )

    try:
        action = PLANNER_PARSER.parse(raw_text)
    except Exception:
        action = _extract_json(raw_text)

    if action.get("action") not in {"tool_call", "finalize"}:
        raise ValueError("invalid planner response: unknown action")
    if action["action"] == "tool_call":
        if action.get("tool_name") not in allowed_tools:
            raise ValueError("invalid planner response: tool not allowed")
        if not isinstance(action.get("arguments", {}), dict):
            raise ValueError("invalid planner response: arguments must be object")
    return action


def plan_next_action_mock(
    allowed_tools: list[str],
    customer_id: str,
    transactions_path: str,
    risk_label: str,
    iteration: int,
    risk_label_definition: dict[str, Any],
) -> dict[str, Any]:
    playbook = risk_label_definition.get("playbook_steps", [])
    preferred_tools: list[str] = []
    if playbook:
        idx = min(max(iteration, 0), len(playbook) - 1)
        preferred_tools = list(playbook[idx].get("preferred_tools", []))
    if not preferred_tools:
        preferred_tools = {
            "round_amount": ["tool_round_amount_txn", "tool_time_window_txn"],
            "structuring": ["tool_time_window_txn", "tool_counterparty_txn"],
        }.get(risk_label, [])

    tool_name = ""
    for t in preferred_tools:
        if t in allowed_tools:
            tool_name = t
            break
    if not tool_name:
        tool_name = allowed_tools[0] if allowed_tools else "tool_round_amount_txn"
    return {
        "action": "tool_call",
        "tool_name": tool_name,
        "arguments": {
            "customer_id": customer_id,
            "transactions_path": transactions_path,
        },
    }


def fallback_finalize(reason: str) -> dict[str, Any]:
    return {
        "action": "finalize",
        "satisfied": False,
        "reason": reason,
    }


def summarize_report_with_llm(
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
    model_name = model or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL

    rendered = SUMMARY_PROMPT.format_messages(
        customer_id=customer_id,
        risk_label=risk_label,
        candidate_txn_ids=candidate_txn_ids,
        tool_observations=tool_observations,
        transcript=transcript[-12:],
    )
    system_prompt = rendered[0].content
    user_prompt = rendered[1].content

    return _gemini_generate_text(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        model_name=model_name,
        max_output_tokens=900,
        temperature=0,
    )


def summarize_report_mock(
    *,
    customer_id: str,
    risk_label: str,
    tool_observations: list[dict[str, Any]],
    candidate_txn_ids: list[str],
) -> str:
    total_rows = sum(int(o.get("row_count", 0)) for o in tool_observations)
    unique_txn_ids = list(dict.fromkeys(candidate_txn_ids))
    lines: list[str] = []

    lines.append("## Investigation Scope")
    lines.append(f"- customer_id: {customer_id}")
    lines.append(f"- risk_label: {risk_label}")
    lines.append(f"- total_tool_calls: {len(tool_observations)}")

    lines.append("")
    lines.append("## Iteration Findings")
    if not tool_observations:
        lines.append("- No tool calls executed.")
    else:
        for obs in tool_observations:
            it = obs.get("iteration")
            tool_name = obs.get("tool_name")
            row_count = obs.get("row_count", 0)
            args = obs.get("args", {})
            sample_ids = obs.get("sample_txn_ids", [])
            evidence_preview = obs.get("evidence_preview", [])
            lines.append(
                f"- Iteration {it}: tool={tool_name}, row_count={row_count}, "
                f"sample_txn_ids={sample_ids}, args={args}"
            )
            if tool_name == "tool_round_amount_txn" and row_count > 0:
                threshold = args.get("min_amount", 1000)
                lines.append(
                    f"  - Why suspicious: amount is an integer and amount >= {threshold}."
                )
            if evidence_preview:
                lines.append(f"  - Evidence preview: {evidence_preview}")

    lines.append("")
    lines.append("## Evidence")
    if total_rows == 0:
        lines.append("- No suspicious transactions identified.")
        lines.append("")
        lines.append("## Conclusion")
        lines.append("- No anomaly detected for current label.")
        return "\n".join(lines)

    cited = unique_txn_ids[:10]
    lines.append(f"- Cited txn_id: {cited}")
    lines.append(f"- Total suspicious rows across calls: {total_rows}")
    lines.append("")
    lines.append("## Conclusion")
    lines.append("- Suspicious signals detected under current risk label.")
    lines.append("- Recommend analyst review and cross-check counterparties/time windows.")
    return "\n".join(lines)
