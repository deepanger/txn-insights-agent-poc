from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class ToolRegistryError(Exception):
    pass


def load_registry(path: str | Path = "tool_registry.yaml") -> dict[str, Any]:
    p = Path(path)
    if not p.exists():
        raise ToolRegistryError(f"registry file not found: {p}")

    with p.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    if "risk_labels" not in raw or "tools" not in raw:
        raise ToolRegistryError("registry must contain 'risk_labels' and 'tools'")

    return raw


def ensure_tool_allowed(registry: dict[str, Any], risk_label: str, tool_name: str) -> dict[str, Any]:
    labels = registry.get("risk_labels", {})
    tools = registry.get("tools", {})

    if risk_label not in labels:
        raise ToolRegistryError(f"unknown risk_label: {risk_label}")

    allowed = labels[risk_label].get("allowed_tools", [])
    if tool_name not in allowed:
        raise ToolRegistryError(f"tool '{tool_name}' is not allowed for risk_label '{risk_label}'")

    if tool_name not in tools:
        raise ToolRegistryError(f"tool definition missing: {tool_name}")

    return tools[tool_name]


def get_allowed_tools(registry: dict[str, Any], risk_label: str) -> list[str]:
    labels = registry.get("risk_labels", {})
    if risk_label not in labels:
        raise ToolRegistryError(f"unknown risk_label: {risk_label}")
    return list(labels[risk_label].get("allowed_tools", []))
