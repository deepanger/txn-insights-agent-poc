# AGENTS.md

## Purpose
This file captures the implementation-critical conventions for this repository so future agents can continue work without re-deciding architecture.

## Stack and Runtime
- Python managed by `uv`.
- Core libs: `langgraph`, `langchain-core`, `duckdb`, `jinja2`, `anthropic`, `python-dotenv`.
- Run setup:
  - `uv sync`
- Run tests:
  - `uv run pytest -q`
- Run app:
  - `uv run python main.py --customer-id <ID> --risk-label <LABEL> --max-iterations 3`

## Architecture (Locked)
- Single run investigates exactly one `risk_label`.
- LangGraph runtime uses **ToolNode** tool execution, not custom SQL-exec nodes.
- High-level flow:
  - `init_context -> agent -> tools(ToolNode) -> observe -> decide -> (agent|report)`
- Agent output protocol (from `llm_utils.py`):
  - `{"action":"tool_call","tool_name":"...","arguments":{...}}`
  - `{"action":"finalize","satisfied":bool,"reason":"..."}`

## State Contract (Minimal)
Defined in `state.py`:
- Inputs: `customer_id`, `risk_label`, `registry_path`, `transactions_path`, `kyc_path`, `use_llm`, `llm_model`, `env_file`, `max_iterations`, `allow_free_sql`
- Runtime: `messages`, `iteration`, `done`, `allowed_tools`, `customer_profile`, `txn_profile`, `risk_label_guidance`, `risk_label_definition`, `tool_strategy_hints`, `planning_feedback`, `planner_source`, `planner_action`, `stop_reason`, `last_error`
- Outputs: `tool_observations`, `final_summary`, `final_report`, `final_txn_ids`

Do not re-introduce large intermediate state fields unless required.

## Tools and Registry
- Tool definitions are in `tools_sql.py`.
- Registry config is `tool_registry.yaml`.
- Registry must define:
  - `risk_labels.<label>.allowed_tools`
  - `tools.<tool_name>.kind`
  - `tools.<tool_name>.param_schema`
  - `tools.<tool_name>.defaults`
- Tool args must be schema-validated via `tool_registry.py` before execution.

## SQL Policies (Locked)
### Template tools
- SQL rendered by Jinja templates under `templates/`.
- Current templates include:
  - `round_amt.sql`, `time_window.sql`, `structuring_burst.sql`, `counterparty.sql`, `high_value.sql`
  - `frequency_summary.sql`, `daily_agg.sql`, `in_out_ratio.sql`, `top_counterparty.sql`, `recent_spike.sql`, `linked_pattern.sql`

### Free-SQL tool
- Use `tool_sql_query_freeform` with **where-clause only** input.
- Policy: `single_table_readonly`.
- Must block dangerous patterns (`SELECT/FROM/JOIN/UNION/DDL/DML/comments/;`).
- Must enforce field whitelist and parenthesis-depth checks.

## LLM and dotenv
- `.env` keys:
  - `ANTHROPIC_API_KEY` (required for live LLM)
  - `ANTHROPIC_BASE_URL` (optional)
  - `ANTHROPIC_MODEL` (optional)
- Example file: `.env.example`.
- If LLM config fails, planner must safely fallback to mock behavior.

## Data
- Large raw source files are under `data/` and ignored by git.
- POC extraction script:
  - `uv run python scripts/prepare_poc_dataset.py --customers 10`
- Default runtime data:
  - `data/poc_transactions.csv`
  - `data/poc_kyc.csv`

## Delivery Discipline
- Implement incrementally.
- Prefer one logical change per commit.
- For new behavior, add/adjust tests under `tests/`.
- Keep docs in sync:
  - `docs/AML_Investigation_Agent_POC_PRD.md`
  - `docs/IMPLEMENTATION_PLAN.md`
