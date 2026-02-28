# AML Investigation Agent POC 实施计划（渐进式）

## 1. 实施原则
- 每次只增加一个小能力，保持可回滚。
- 每一步都要求“可运行 + 可验证”。
- 始终遵守单次单 `risk_label` 调查约束。
- 使用 `uv` 管理依赖和运行命令，避免环境漂移。
- 使用 `LangGraph` 编排 ReAct 节点与状态流转。

## 2. 分阶段计划

### Phase 0：工程初始化（uv）（0.5 天）
- 目标：建立可复现 Python 工程环境。
- 功能：初始化 `pyproject.toml`，安装 `langgraph`、`duckdb`、`jinja2` 等依赖并生成 `uv.lock`。
- 交付物：`pyproject.toml`、`uv.lock`、基础运行命令。
- DoD：
  - 可通过 `uv run` 执行脚本。
  - 新环境拉起后无需手工补依赖。

### Phase 1：数据准备基线（0.5 天）
- 目标：稳定产出小样本数据。
- 功能：运行 `scripts/prepare_poc_dataset.py`，按 `round_amount/structuring/control` 生成合成数据，输出 `data/poc_transactions.csv` 与 `data/poc_kyc.csv`。
- 交付物：POC 交易与 KYC 文件。
- DoD：
  - 可生成约 10 个 customer。
  - DuckDB 能成功读取两个文件。

### Phase 2：最小主流程（单轮固定工具）（0.5 天）
- 目标：跑通最小闭环。
- 功能：输入 `customer_id + risk_label`，执行 1 个固定工具查询，输出简要结果。
- 交付物：`main.py` 最小可运行版本。
- DoD：
  - 命令行可执行。
  - 查询结果可打印并包含 `row_count`。

### Phase 3：工具注册表与标签绑定（1 天）
- 目标：把工具调用配置化。
- 功能：新增 `tool_registry.yaml`，定义 `risk_label -> tools[]` 映射（每类约 10 个）。
- 交付物：`tool_registry.yaml` + 注册加载逻辑。
- DoD：
  - 不同 label 只能访问各自绑定工具。
  - 非绑定工具调用会被拒绝。

### Phase 3.5：Risk Label 定义与调查剧本（0.5 天）
- 目标：让规划不再“只看工具列表”，而是“按标签定义调查”。
- 功能：新增 `risk_labels.py`，定义 `definition/objective/signals/playbook_steps/stop_conditions/required_evidence`。
- 交付物：`risk_labels.py` + 在 `init_context` 加载逻辑。
- DoD：
  - Planner 输入包含 `customer_profile + risk_label_definition`。
  - mock planner 可按 playbook 步骤切换工具。

### Phase 4：LangGraph 状态图骨架（1 天）
- 目标：把流程迁移到图编排。
- 功能：定义最小执行态 `state.py` 与 `graph.py`，接通基础节点：`init_context -> agent -> ToolNode -> observe -> decide -> report`。
- 交付物：LangGraph 可运行骨架。
- DoD：
  - 图可执行并返回最终状态。
  - 节点间状态传递稳定可追踪。

### Phase 5：LLM Planner（参数模式）（1 天）
- 目标：让 LLM 选择工具并给参数。
- 功能：实现 `tool_name + params + satisfied` 输出；加入 schema 校验与回退参数；支持 `python-dotenv` 加载 `.env`，调用 Gemini Developer API（`google-genai`，可选 `GEMINI_BASE_URL`）。
- 交付物：`llm_utils.py` + `.env.example` + 参数校验逻辑。
- DoD：
  - JSON 合法可执行。
  - JSON 非法能自动回退到安全默认参数。

### Phase 6：ReAct 迭代控制（1 天）
- 目标：从单轮升级为多轮循环。
- 功能：实现 `Plan -> Act -> Observe -> Decide`，增加 observation memory、`max_iterations`、早停条件。
- 交付物：迭代执行器。
- DoD：
  - 至少能完成 2 轮迭代。
  - 达到 `max_iterations` 或 `satisfied=true` 时正确停止。

### Phase 7：WHERE 条件受控模式（1 天）
- 目标：支持 LLM 输出 where 条件但保持安全。
- 功能：新增 `tool_sql_query_freeform`；白名单字段、关键字拦截、仅单表只读、禁止 JOIN/子查询/UNION。
- 交付物：where 校验与执行模块。
- DoD：
  - 合法 where 可执行。
  - 危险语句（如 UNION/注释/DDL）被拦截并回退。

### Phase 8：单标签 SAR 报告（0.5 天）
- 目标：生成可追溯输出。
- 功能：新增 `summary_node`，基于 `state.messages + tool_observations` 汇总生成单 label 报告，必须引用真实 `txn_id`。
- 交付物：Summary 模块。
- DoD：
  - 报告含风险结论与证据说明。
  - 报告中的 `txn_id` 全部可在查询结果中找到。

### Phase 9：回归样例与文档（0.5 天）
- 目标：固化质量，避免回归。
- 功能：补 3 组回归样例（`structuring`、`round_amount`、空结果），并新增固定10客户 performance 评估脚本与 Notebook，完善 README。
- 交付物：测试样例 + 文档。
- DoD：
  - 3 组样例均通过。
  - README 覆盖运行命令、输入输出、限制说明。
  - `scripts/eval_performance.py` 可输出指标与报告。
  - `notebooks/performance_eval.ipynb` 可一键运行并查看结果。

## 3. 里程碑与节奏
- M1：Phase 0-2 完成，`uv` 环境与最小闭环可运行。
- M2：Phase 3-5 完成，配置化工具 + LangGraph + LLM 选工具可用。
- M3：Phase 6-7 完成，ReAct 迭代与 where 受控模式可用。
- M4：Phase 8-9 完成，报告与回归样例齐备。

## 4. 建议执行方式
- 每完成一个 Phase 就打一个可运行版本标签（例如 `v0.1`、`v0.2`）。
- 每个 Phase 只接受对应范围变更，避免范围漂移。
- 优先保证可用性与可审计性，再扩展工具数量。
- 推荐命令：
  - `uv sync`
  - `uv run python scripts/prepare_poc_dataset.py --customers 12 --round-customers 4 --struct-customers 4 --months 4`
  - `uv run python main.py --customer-id <ID> --risk-label <LABEL>`
