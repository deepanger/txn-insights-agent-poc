# txn-insights-agent-poc

AML Investigation Agent POC，基于 **LangGraph ToolNode + DuckDB + Claude(可选)**。

![LangGraph Workflow](./graph_visualization.png)

## 功能概览
- 单次只调查一个 `risk_label`
- ReAct 风格循环：`init_context -> agent -> tools -> observe -> decide -> summary`
- 工具执行采用 LangGraph `ToolNode`
- 支持两类工具：
  - 模板 SQL 工具（Jinja2 + DuckDB）
  - 受控 free-SQL 工具（仅 where_clause，带安全校验）
- 每个 `risk_label` 绑定约 10 个调查工具（核心工具 + 聚合/关联分析工具）
- 每个 `risk_label` 具备详细定义和调查 playbook（不是简单描述）
- 支持 `.env` 配置 Claude API，缺失时自动回退 mock planner

## 环境要求
- Python 3.11+
- `uv`

## 安装
```bash
uv sync
```

## 环境变量
复制并编辑：
```bash
cp .env.example .env
```

可用变量：
- `ANTHROPIC_API_KEY`（启用真实 LLM 时必填）
- `ANTHROPIC_BASE_URL`（可选）
- `ANTHROPIC_MODEL`（可选）

## 数据准备
使用风险标签驱动的 mock 生成器创建 POC 数据（含可疑样本与对照样本）：
```bash
uv run python scripts/prepare_poc_dataset.py \
  --customers 12 \
  --round-customers 4 \
  --struct-customers 4 \
  --months 4 \
  --seed 42
```

默认运行数据：
- `data/poc_transactions.csv`
- `data/poc_kyc.csv`

风险标签定义：
- `risk_labels.py`（包含定义、信号、调查步骤、停止条件、证据要求）

## 运行
基础运行（mock planner）：
```bash
uv run python main.py \
  --customer-id 100428A08 \
  --risk-label round_amount \
  --kyc data/poc_kyc.csv \
  --max-iterations 3
```

启用 LLM planner：
```bash
uv run python main.py \
  --customer-id 100428A08 \
  --risk-label round_amount \
  --kyc data/poc_kyc.csv \
  --use-llm \
  --env-file .env
```

允许 free-SQL 工具：
```bash
uv run python main.py \
  --customer-id 100428A08 \
  --risk-label structuring \
  --kyc data/poc_kyc.csv \
  --use-llm \
  --allow-free-sql
```

## 测试
```bash
uv run pytest -q
```

## 关键文件
- `main.py`：CLI 入口
- `graph.py`：LangGraph 状态图与循环
- `state.py`：最小化 state 定义
- `risk_labels.py`：风险标签详细定义与调查 playbook
- `tools_sql.py`：所有 ToolNode 工具实现与 SQL 安全校验
- `tool_registry.yaml`：`risk_label -> allowed_tools` 与工具元数据
- `tool_registry.py`：registry 加载与参数校验
- `llm_utils.py`：dotenv + Claude 调用与 planner 协议
- `templates/*.sql`：模板 SQL
- `docs/AML_Investigation_Agent_POC_PRD.md`：PRD
- `docs/IMPLEMENTATION_PLAN.md`：实施计划
- `AGENTS.md`：协作约定

## 说明
- `tool_sql_query_freeform` 只允许单表只读条件表达式，不允许 JOIN/UNION/子查询/DDL/DML。
- Planner 先读取 `customer_profile(KYC)` 和 `risk_label_definition`，再决定下一步工具。
- 最终报告由 `summary` 节点基于最近 12 条消息 + 全部工具观察生成，并引用真实 `txn_id`。
- 当前为 POC，重点是可解释、可追溯、可迭代。
