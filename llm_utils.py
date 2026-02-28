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


def plan_tool_call_with_claude(
    *,
    risk_label: str,
    customer_id: str,
    allowed_tools: list[str],
    selected_tool: str,
    defaults: dict[str, Any],
    model: str | None = None,
    env_file: str = ".env",
) -> dict[str, Any]:
    load_env(env_file)
    client = _get_client()

    model_name = model or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL

    system_prompt = (
        "You are an AML planner. Return strict JSON only. "
        "Do not include markdown."
    )

    user_prompt = f"""
Given this investigation context, return one JSON object with keys:
- tool_name (string)
- params (object)
- satisfied (boolean)
- reason (string)

Constraints:
- tool_name must be one of: {allowed_tools}
- prefer selected tool: {selected_tool}
- keep params conservative and safe

Context:
- risk_label: {risk_label}
- customer_id: {customer_id}
- default params: {defaults}
""".strip()

    resp = client.messages.create(
        model=model_name,
        max_tokens=300,
        temperature=0,
        system=system_prompt,
        messages=[{"role": "user", "content": user_prompt}],
    )

    text_chunks: list[str] = []
    for block in resp.content:
        if getattr(block, "type", "") == "text":
            text_chunks.append(block.text)
    raw_text = "\n".join(text_chunks)
    plan = _extract_json(raw_text)

    if "tool_name" not in plan or "params" not in plan:
        raise ValueError("invalid planner response: missing tool_name or params")

    if plan["tool_name"] not in allowed_tools:
        raise ValueError("invalid planner response: tool not allowed")

    if "satisfied" not in plan:
        plan["satisfied"] = False
    if "reason" not in plan:
        plan["reason"] = "planned via Claude"

    return plan


def plan_tool_call_mock(selected_tool: str, defaults: dict[str, Any]) -> dict[str, Any]:
    return {
        "tool_name": selected_tool,
        "params": defaults,
        "satisfied": False,
        "reason": "mock planner",
    }
