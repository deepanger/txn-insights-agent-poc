# txn-insights-agent-poc

AML Investigation Agent POC，基于 **LangGraph ToolNode + DuckDB + SiliconFlow(可选)**。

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
- 支持 `.env` 配置 SiliconFlow API，缺失时自动回退 mock planner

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
- `SILICONFLOW_API_KEY`（启用真实 LLM 时必填）
- `SILICONFLOW_BASE_URL`（可选，默认 `https://api.siliconflow.cn/v1`）
- `SILICONFLOW_MODEL`（可选，默认 `Pro/zai-org/GLM-4.7`）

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
- `data/poc_truth.csv`
- `data/poc_eval_customers.csv`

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

查看详细执行进度日志：
```bash
uv run python main.py --customer-id 100428A08 --risk-label structuring --use-llm --log-level DEBUG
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

## Performance 评估闭环
按固定10客户（分层样本）对 `round_amount` 和 `structuring` 批量评估：
```bash
uv run python scripts/eval_performance.py \
  --transactions data/poc_transactions.csv \
  --kyc data/poc_kyc.csv \
  --truth data/poc_truth.csv \
  --eval-customers data/poc_eval_customers.csv \
  --risk-labels round_amount,structuring \
  --use-llm \
  --allow-free-sql \
  --output-dir data/perf \
  --log-level INFO
```

输出文件：
- `data/perf/run_YYYYMMDD_HHMMSS/run_results.csv`
- `data/perf/run_YYYYMMDD_HHMMSS/metrics_by_label.csv`
- `data/perf/run_YYYYMMDD_HHMMSS/metrics_overall.json`
- `data/perf/run_YYYYMMDD_HHMMSS/report.md`
- `data/perf/run_YYYYMMDD_HHMMSS/run_details.jsonl`（每个 customer+label 一条完整运行明细，含 summary/report/调用结果）
- `data/perf/run_YYYYMMDD_HHMMSS/eval.log`（本次 eval 完整日志）
- `data/perf/latest/*`（最新一次运行结果快照）
- `data/perf/LATEST_RUN`（记录最新 run 目录名）

可选指定运行名（避免覆盖并便于追踪）：
```bash
uv run python scripts/eval_performance.py --output-dir data/perf --run-name exp_round_struct_v1
```

查看更详细进度日志：
```bash
uv run python scripts/eval_performance.py --output-dir data/perf --log-level DEBUG
```

评估 Notebook：
- `notebooks/performance_eval.ipynb`（一键运行评估并查看指标、混淆矩阵、错误样本）

## 关键文件
- `main.py`：CLI 入口
- `scripts/eval_performance.py`：固定cohort performance评估
- `graph.py`：LangGraph 状态图与循环
- `state.py`：最小化 state 定义
- `risk_labels.py`：风险标签详细定义与调查 playbook
- `tools_sql.py`：所有 ToolNode 工具实现与 SQL 安全校验
- `tool_registry.yaml`：`risk_label -> allowed_tools` 与工具元数据
- `tool_registry.py`：registry 加载与参数校验
- `llm_utils.py`：dotenv + SiliconFlow 调用与 planner 协议
- `templates/*.sql`：模板 SQL
- `docs/AML_Investigation_Agent_POC_PRD.md`：PRD
- `docs/IMPLEMENTATION_PLAN.md`：实施计划
- `AGENTS.md`：协作约定
- `notebooks/performance_eval.ipynb`：评估执行与结果可视化

## 说明
- `tool_sql_query_freeform` 只允许单表只读条件表达式，不允许 JOIN/UNION/子查询/DDL/DML。
- Planner 先读取 `customer_profile(KYC)` 和 `risk_label_definition`，再决定下一步工具。
- 最终报告由 `summary` 节点基于最近 12 条消息 + 全部工具观察生成，并引用真实 `txn_id`。
- 当前为 POC，重点是可解释、可追溯、可迭代。
