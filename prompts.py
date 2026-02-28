from __future__ import annotations

from langchain_core.prompts import ChatPromptTemplate

# Step: Agent planning node (graph.py::_agent_node)
# Purpose: ask LLM to decide next action in ReAct loop.
PLANNER_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            (
                "You are an AML ReAct planner. "
                "Return strict JSON only without markdown. "
                "Schema: either tool_call or finalize."
            ),
        ),
        (
            "human",
            """
Return one JSON object in one of these forms:
1) {{"action":"tool_call","tool_name":"...","arguments":{{...}}}}
2) {{"action":"finalize","satisfied":true/false,"reason":"..."}}

Constraints:
- tool_name must be one of: {allowed_tools}
- Keep arguments safe and simple
- Use the risk label playbook as guidance, but choose tools based on current evidence.

Context:
- risk_label: {risk_label}
- customer_id: {customer_id}
- customer_profile: {customer_profile}
- txn_profile: {txn_profile}
- risk_label_guidance: {risk_label_guidance}
- risk_label_definition: {risk_label_definition}
- iteration: {iteration}
- prior_observations: {prior_observations}

Decision requirements:
- Explain why this tool is selected for current playbook step.
- Prefer collecting new evidence over repeating identical calls.
""".strip(),
        ),
    ]
)

# Step: Final summary node (graph.py::_summary_node)
# Purpose: generate a human-readable investigation report from full context.
SUMMARY_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            (
                "You are an AML investigation assistant. "
                "Write a concise human-readable report. "
                "Only cite txn_id from provided candidate_txn_ids."
            ),
        ),
        (
            "human",
            """
Generate a report with sections:
1) Investigation Scope
2) Iteration Findings
3) Evidence (must include real txn_id)
4) Conclusion and Recommendation

Context:
- customer_id: {customer_id}
- risk_label: {risk_label}
- candidate_txn_ids: {candidate_txn_ids}
- tool_observations: {tool_observations}
- transcript: {transcript}

Rules:
- If no suspicious evidence, state no anomaly.
- Do not invent txn_id outside candidate_txn_ids.
- Include per-iteration findings: tool_name, row_count, and key parameters.
- If tool is round amount, explicitly explain: amount is integer and above threshold.
- Include a compact evidence preview with txn_id, txn_dt, amount, counter_party.
""".strip(),
        ),
    ]
)
