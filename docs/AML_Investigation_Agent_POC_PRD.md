# AML Investigation Agent（ReAct Agent）POC 产品需求文档（PRD）

## 1. 文档信息
- 产品名称：AML Investigation Agent POC
- 版本：v1.5
- 文档目的：定义一个“低代码量、高可行性”的反洗钱调查概念验证方案
- 核心原则：`单次单 risk label + LangGraph ToolNode 调用工具 + DuckDB 确定性计算 + LLM 生成 SAR`

## 2. 背景与问题
传统“将全量交易数据直接喂给 LLM”的方案存在明显缺陷：
- 长上下文限制导致关键信息丢失
- 算术与统计不稳定，容易产生误判
- 报告中可能出现“幻觉式证据”

本项目采用 ReAct 语义层架构：由 LangGraph 管理状态与节点流转，LLM 基于增强 KYC 与当前 risk label 在受控工具集中迭代选择下一步查询；工具底层由 DuckDB + 预置 SQL 模板执行确定性计算；LLM 基于每轮观察结果继续调查或停止并产出结论。

## 3. 项目目标
1. 构建可运行的 AML 调查 POC，支持单客户调查闭环。
2. 验证“结构化查询优先”可显著降低幻觉风险。
3. 验证单次单 label 调查可提升过程可控性与可解释性。
4. 验证 ReAct 迭代机制：根据上轮结果持续调用合适工具。
5. 输出包含真实交易 ID 的简短 SAR 风险摘要。

## 4. 范围定义

### 4.1 In Scope（本期范围）
- 本地 CSV 数据加载：`kyc.csv`、`transactions.csv`
- 支持基于风险标签规则生成 POC 合成样本（可疑 + 对照）
- DuckDB 执行聚合统计与风险查询
- Jinja2 模板化 SQL + 查询工具封装
- 工具注册表（Tool Registry）：工具名、参数 schema、底层 SQL 模板映射
- 风险标签配置（Label Config）：每个 `risk_label` 人为绑定一组工具（约 10 个）
- 使用 `uv` 进行 Python 依赖与运行管理（`pyproject.toml` + `uv.lock`）
- 使用 `LangGraph` 实现 ReAct 状态图（Agent/ToolNode/Observe/Decide/Report）
- 使用 `python-dotenv` 加载 Claude 配置（`ANTHROPIC_API_KEY`、可选 `ANTHROPIC_BASE_URL`）
- LLM ReAct 决策：基于增强 KYC 与上轮观察结果，选择工具并生成查询参数
- 可选 WHERE 条件模式：LLM 提供受限 where 条件，由模板拼接执行
- 迭代执行控制：支持最大轮次、提前停止（结果满意）
- 无 API Key 时支持 `call_llm` Mock 模式

### 4.2 Out of Scope（本期不做）
- 多租户、权限体系、审计系统
- 实时流式交易处理
- 前端 UI 与案件工作流系统
- 生产级模型治理与在线评估平台

## 5. 目标用户与使用场景
- 用户：合规分析师、AML 调查员、数据科学/风控工程师
- 场景：对指定客户按单一风险标签进行调查，识别对应模式并输出可追溯结论。

## 6. 功能需求（Functional Requirements）

### FR-1 数据层（Mock Data）
- 系统应提供并读取两份 CSV：
  - `kyc.csv`：`customer_id, job, age, risk_rating`
  - `transactions.csv`：`txn_id, customer_id, txn_dt, amount, counter_party, txn_type`
- 数据中应包含可复现的可疑样本（如拆分交易、整数异常）。
- 系统应支持离线 mock 数据生成：
  - 按 `round_amount` 规则生成可疑客户样本
  - 按 `structuring` 规则生成可疑客户样本
  - 生成对照（control）客户样本
  - 输出增强 KYC（职业、年龄、风险等级及统计特征）
  - 输出文件：`data/poc_transactions.csv`、`data/poc_kyc.csv`

### FR-2 Profiler（增强画像）
- 输入：`customer_id`
- 输出：客户 KYC + 多维行为画像（用于驱动 LLM 工具选择与参数配置）
- 画像维度至少包含：
  - 基础规模：总笔数、均值、最大值、总交易量
  - 时序特征：近 7 天交易笔数、近 30 天交易量、最大单日交易额
  - 行为分布：转入/转出占比、整数金额占比
  - 对手方特征：唯一对手方数量、Top1 对手方占比（集中度）
  - 偏离特征：最近 7 天均值 / 历史均值（baseline deviation）
- 画像输出要求：
  - 统一为结构化 JSON（字段名固定，便于 LLM 稳定消费）
  - 缺失值显式填充（如 0 或 `null`）
  - 金额统一精度，日期统一 ISO 格式

### FR-3 Single Label Scope（单标签调查约束）
- 每次调查请求必须显式传入一个 `risk_label`（如 `structuring`、`round_amount`）。
- 一次运行仅允许围绕该 `risk_label` 展开，不跨标签并发推理。
- 最终报告标题、证据筛选和停止判断均绑定该 `risk_label`。

### FR-4 Toolset Registry（工具集与标签绑定）
- 系统维护基础工具集（SQL 模板 + 查询工具封装）。
- 每个 `risk_label` 人为绑定约 10 个工具，示例：
  1. `tool_time_window_txn`：查询某时间段交易
  2. `tool_counterparty_txn`：查询与某对手方交易
  3. `tool_round_amount_txn`：查询整数金额交易
  4. `tool_high_value_txn`：查询高金额交易
  5. `tool_frequency_summary`：查询交易频次汇总
  6. `tool_daily_agg`：查询按日聚合
  7. `tool_in_out_ratio`：查询流入流出占比
  8. `tool_top_counterparty`：查询对手方集中度
  9. `tool_recent_spike`：查询近期交易突增
  10. `tool_linked_pattern`：查询关联模式片段
- LLM 每轮只能从当前 label 的绑定工具中选择。

### FR-5 ReAct Planner（LLM 工具决策）
- 输入：`risk_label`、增强 KYC、历史 observation、当前轮次上下文
- 输出：单轮工具调用计划 JSON
- 强制要求：
  - 规划前必须先加载客户 KYC/profile，再做工具选择
  - 必须读取当前 label 的详细定义与调查 playbook
  - 必须选择当前 label 白名单内工具
  - 必须输出工具参数（窗口、阈值、对手方、最小金额等）
  - 输出必须为可解析 JSON

### FR-5.1 Risk Label Definition（标签定义与调查剧本）
- 系统应维护 `risk label` 的结构化定义，至少包含：
  - `definition`（风险定义）
  - `investigation_objective`（调查目标）
  - `signals`（关键异常信号）
  - `playbook_steps`（按轮次调查步骤与优先工具）
  - `stop_conditions`（可停止条件）
  - `required_evidence`（报告所需证据）
- Planner 每轮应参考上述定义，避免无意义重复调用。

### FR-6 SQL Parameter Mode（参数与 WHERE 条件模式）
- 默认模式：LLM 输出结构化参数，由模板渲染 SQL。
- 可选模式：LLM 输出 `where_clause` 片段，仅用于模板中的 WHERE 槽位。
- `where_clause` 必须通过安全校验：
  - 仅允许白名单字段与比较操作符
  - 禁止子查询、UNION、注释、DDL/DML 关键字
  - 通过受限语法校验后执行（当前实现为受控拼接）
  - 仅允许单表只读查询（`transactions`），禁止 JOIN/子查询/UNION

### FR-7 Tool Execution Layer（工具执行层）
- 工具底层由 `DuckDB + Jinja2 SQL 模板`组成。
- 每个工具支持：参数校验、独立执行、结果 DataFrame 输出、错误回传。
- 每轮执行产出标准 observation：`tool_name`、`params`、`row_count`、`sample_txn_ids`、`summary`。

### FR-8 Iteration Controller（迭代控制）
- 系统按 ReAct 循环执行：`Plan -> Act -> Observe -> Decide`。
- 每轮 observation 写入 memory，并反馈给下一轮 Planner。
- 停止条件：
  - 达到 `max_iterations`
  - LLM 返回 `satisfied=true`
  - 无可用下一步工具

### FR-9 Reporter（LLM 报告生成）
- 输入：当前 `risk_label` 下的 observation 汇总。
- 输出：该标签的简短调查结论（SAR 摘要）。
- 强制要求：
  - 必须引用真实 `txn_id`
  - 解释可疑原因
  - 若无结果，明确输出“无异常”

### FR-10 Performance Evaluation Loop（评估闭环）
- 系统应支持固定 cohort（10 客户）批量评估，覆盖 `round_amount` 与 `structuring`。
- 系统应使用合成真值文件对每次运行输出进行对照，计算客户级二分类指标。
- 指标至少包含：
  - `TP/FP/TN/FN`
  - `precision/recall/f1/accuracy`
  - `planner_error_rate`、`avg_iterations`
- 阳性判定规则：
  - 以工具观测中的真实证据为准：`sample_txn_ids` 去重后数量 > 0 判定为阳性。
- 评估输出文件：
  - `run_results.csv`
  - `metrics_by_label.csv`
  - `metrics_overall.json`
  - `report.md`

## 7. 非功能需求（Non-Functional Requirements）
- 准确性：数值与筛选结果以 DuckDB 为唯一真值来源
- 可解释性：每轮决策、工具、参数、结果均可追溯
- 可扩展性：新增风险标签或工具无需重构主循环
- 稳定性：参数和 where 条件必须通过 schema 与安全校验
- 安全性：where 条件模式需严格白名单和关键字拦截
- 易用性：单文件主程序 `main.py` 可直接运行
- 工程一致性：通过 `uv run` 执行，确保环境与依赖可复现
- 本地可运行：无外部依赖服务时可通过 Mock 验证流程

## 8. 系统架构与流程

### 8.1 ReAct Agent 循环（单标签）
1. `Profile & Context Loading`：加载 KYC + 增强画像
2. `Risk Label Definition Loading`：加载该标签定义与调查 playbook
3. `Label Binding`：选择本次 `risk_label` 及其可用工具集
4. `Plan (LLM)`：基于 KYC + 标签定义 + 历史观察选择下一工具并给出参数/where 条件
5. `Act (Tool)`：调用 DuckDB 工具执行 SQL 模板
6. `Observe`：记录结构化结果并写入 memory
7. `Decide`：判断继续迭代或停止
8. `Summary (LLM)`：汇总全部消息和观察结果，输出该 label 的可读调查报告
   - 当前实现为最近 12 条消息 + 全部工具观察结果

### 8.2 设计原则
- 单次只调查一个 risk label
- LLM 不直接执行自由 SQL
- LLM 只能调用白名单工具并输出受控参数
- 结构化计算与聚合由数据库完成
- 每轮调用可审计（工具名、参数、结果摘要、停止原因）
- 流程编排由 LangGraph 负责，状态通过 Typed State 显式传递
- 工具执行由 `ToolNode` 承担，非工具节点只负责规划与状态更新

### 8.4 LangGraph 节点设计（实现约定）
- `init_context_node`：加载 KYC、标签定义、允许工具集合
- `agent_node`：LLM 生成 `tool_call/finalize` 动作
- `tools_node (ToolNode)`：执行注册工具
- `observe_node`：提取工具结果摘要写入 observation
- `decide_node`：判断继续迭代或停止
- `summary_node`：读取最近消息窗口（当前 12 条）+ `tool_observations` 生成可读报告（含真实 txn_id）

### 8.3 ASCII 流程图
```text
+---------------------------+
| Start Investigation       |
| Input: customer_id,label  |
+------------+--------------+
             |
             v
+---------------------------+
| Load KYC + Profile        |
+------------+--------------+
             |
             v
+---------------------------+
| Bind Label Toolset        |
| ~10 tools for this label  |
+------------+--------------+
             |
             v
+---------------------------+
| Plan (LLM)                |
| choose tool + parameters  |
| optional where_clause     |
+------------+--------------+
             |
             v
+---------------------------+
| Validate Plan             |
| schema + whitelist        |
+-----+---------------+-----+
      |               |
    pass            fail
      |               |
      v               v
+----------------+  +----------------------+
| Act (DuckDB)   |  | Repair / Fallback    |
| run SQL tool   |  | default safe params  |
+-------+--------+  +----------+-----------+
        |                      |
        +----------+-----------+
                   |
                   v
+---------------------------+
| Observe                   |
| save rows, txn_ids, notes |
+------------+--------------+
             |
             v
+---------------------------+
| Decide                    |
| satisfied or max_iter ?   |
+-----+---------------+-----+
      |               |
     no              yes
      |               |
      v               v
+----------------+  +----------------------+
| Next Iteration |  | Report (LLM)         |
| back to Plan   |  | label-level SAR text |
+----------------+  +----------+-----------+
                               |
                               v
                     +----------------------+
                     | End Investigation    |
                     +----------------------+
```

## 9. 数据与接口约定

### 9.1 输入
- `customer_id`（例如 `CUST_001`）
- `risk_label`（例如 `structuring` 或 `round_amount`）

### 9.2 单轮工具调用 Schema（示例）
```json
{
  "risk_label": "structuring",
  "tool_name": "tool_time_window_txn",
  "params": {
    "window_days": 5,
    "amount_threshold": 9000,
    "counter_party": null
  },
  "where_clause": "amount >= :amount_threshold AND txn_dt >= :start_dt",
  "satisfied": false,
  "reason": "Need counterparty concentration check"
}
```

### 9.3 核心输出
- 每轮工具结果 DataFrame（按轮次记录）
- observation memory（结构化历史）
- 单标签 SAR 文本报告（含 txn_id）

## 10. 验收标准（Acceptance Criteria）
1. 单标签约束验证：
- 输入 `risk_label=structuring` 时，仅调用 structuring 绑定工具，不得调用其它标签工具。
2. 准确性验证：
- 在 `transactions.csv` 埋入拆分样本后，相关工具可准确命中。
3. 迭代性验证：
- 至少完成 2 轮 `Plan -> Act -> Observe -> Decide`，第二轮决策可引用第一轮 observation。
4. 收敛性验证：
- 达到 `max_iterations` 或 `satisfied=true` 后循环正确停止并记录停止原因。
5. where 条件安全验证：
- 非白名单字段或危险关键字输入会被拦截并回退安全策略。
6. 零幻觉验证：
- 报告中出现的 `txn_id` 必须在任一轮查询结果中真实存在。
7. 可运行性验证：
- 无 API Key 情况下可通过 Mock 完成端到端流程。

## 11. 交付物（Deliverables）
- `main.py`（入口，`uv run` 启动）
- `graph.py`（LangGraph 状态图定义）
- `state.py`（Typed State 定义）
- `llm_utils.py`（真实调用 + Mock 兼容）
- `.env.example`（Claude API 配置示例）
- `scripts/prepare_poc_dataset.py`（大数据抽样与增强 KYC 生成脚本）
- `scripts/prepare_poc_dataset.py`（风险标签驱动的 mock 数据生成脚本）
- `scripts/eval_performance.py`（固定 cohort 的 performance 评估脚本）
- `notebooks/performance_eval.ipynb`（评估一键运行与结果查看）
- `tool_registry.yaml`（标签与工具绑定配置）
- `templates/*.sql`（工具对应 SQL 模板）
- `pyproject.toml`（项目依赖配置）
- `uv.lock`（依赖锁定文件）
- `kyc.csv`
- `transactions.csv`
- `README.md`（运行说明、标签配置、迭代示例）

## 12. 风险与缓解
- 风险：LLM 输出参数或 where 条件不稳定
  - 缓解：schema 校验 + 白名单校验 + 回退参数
- 风险：迭代过多导致成本/时延上升
  - 缓解：`max_iterations` + 早停条件
- 风险：工具绑定不合理导致漏查
  - 缓解：按标签维护基准工具清单与回归样本
- 风险：where 条件模式存在注入风险
  - 缓解：受限语法、参数化执行、关键字拦截

## 13. 里程碑建议
1. M1（Day 1）：数据准备 + DuckDB 建表 + Profiling SQL
2. M2（Day 2）：`uv` 工程初始化 + 依赖锁定 + 工具注册表
3. M3（Day 3）：LangGraph 节点实现（Plan/Validate/Act/Observe/Decide）
4. M4（Day 4）：where 条件模式 + 安全校验 + 回退机制
5. M5（Day 5）：报告生成 + Mock 验收 + README 整理

## 14. 风险标签驱动的 Mock 数据生成方案
- 背景：真实/公开数据与当前 prompt 目标不完全匹配，难以稳定验证标签调查策略。
- 目标：生成可运行小样本，覆盖 `round_amount`、`structuring` 与 `control` 三类客户。
- 输入配置：
  - `--customers`：客户总数
  - `--round-customers`：整数/整额异常客户数
  - `--struct-customers`：拆分交易异常客户数
  - `--months`：历史月份跨度
  - `--seed`：随机种子（保证可复现）
- 输出文件：
  - `data/poc_transactions.csv`（下游查询用交易数据）
  - `data/poc_kyc.csv`（增强 KYC）
  - `data/poc_truth.csv`（标签真值）
  - `data/poc_eval_customers.csv`（固定10客户评估清单）
- 核心步骤：
  1. 生成客户画像与标签分组（round/struct/control）。
  2. 按标签规则生成多月交易：
     - `round_amount`：高比例整数金额、高额整值、对手方集中。
     - `structuring`：窗口内多笔小于阈值交易，累计金额超阈值。
     - `control`：分布平滑、无明显规则命中。
  3. 计算每个客户的交易总量与 laundering 比例，写入增强 KYC。
  4. 生成真值文件与固定评估 cohort 清单（默认 4 round + 4 struct + 2 control）。
- 执行命令（示例）：
```bash
uv run python scripts/prepare_poc_dataset.py \
  --customers 12 \
  --round-customers 4 \
  --struct-customers 4 \
  --months 4 \
  --seed 42
```
