from __future__ import annotations

import json
import os
from urllib import error, request
from typing import Any, Literal

from dotenv import load_dotenv
from langchain_core.output_parsers import JsonOutputParser
from pydantic import BaseModel, Field

from prompts import PLANNER_PROMPT, SUMMARY_PROMPT

DEFAULT_MODEL = "deepseek-ai/DeepSeek-V3.2"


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


def _get_api_config() -> tuple[str, str]:
    api_key = os.getenv("SILICONFLOW_API_KEY")
    if not api_key:
        raise LLMConfigError("missing SILICONFLOW_API_KEY (set in .env)")
    base_url = os.getenv("SILICONFLOW_BASE_URL", "https://api.siliconflow.cn/v1").rstrip("/")
    return api_key, base_url


def _chat_completions_generate_text(
    *,
    system_prompt: str,
    user_prompt: str,
    model_name: str,
    max_output_tokens: int,
    temperature: float,
) -> str:
    api_key, base_url = _get_api_config()
    url = f"{base_url}/chat/completions"
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": max_output_tokens,
    }
    req = request.Request(
        url=url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with request.urlopen(req, timeout=60) as resp:
            body = resp.read().decode("utf-8")
    except error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="ignore")
        raise ValueError(f"chat completions request failed: HTTP {e.code} {detail}") from e
    except Exception as e:
        raise ValueError(f"chat completions request failed: {e}") from e

    try:
        data = json.loads(body)
    except Exception as e:
        raise ValueError(f"invalid chat completions response JSON: {body}") from e

    choices = data.get("choices") or []
    if not choices:
        raise ValueError(f"chat completions response missing choices: {data}")
    content = ((choices[0] or {}).get("message") or {}).get("content")
    if isinstance(content, str) and content.strip():
        return content.strip()
    raise ValueError(f"chat completions response missing text content: {data}")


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
    model_name = model or os.getenv("SILICONFLOW_MODEL") or DEFAULT_MODEL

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

    raw_text = _chat_completions_generate_text(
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
    model_name = model or os.getenv("SILICONFLOW_MODEL") or DEFAULT_MODEL

    rendered = SUMMARY_PROMPT.format_messages(
        customer_id=customer_id,
        risk_label=risk_label,
        candidate_txn_ids=candidate_txn_ids,
        tool_observations=tool_observations,
        transcript=transcript[-12:],
    )
    system_prompt = rendered[0].content
    user_prompt = rendered[1].content

    return _chat_completions_generate_text(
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
