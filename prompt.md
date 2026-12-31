# 任务：构建一个轻量级 AML Agentic Investigation 调查框架

## 一、项目目标

使用 Python 从零构建一个轻量级、独立于 Agent 框架的 AML（反洗钱）智能调查运行时。

这个系统的目标是：当现有机器学习模型识别出高风险 Alert 后，由 AI Agent 自主查询客户信息、交易记录、交易对手方及 KYC 数据，收集相关证据，分析异常行为，并输出结构化调查结果。

当前阶段只需要建立一个可靠、可扩展的调查基础设施。

**本阶段不需要实现完整的 AML 自动决策系统，也不需要训练 False Positive 预测模型。**

核心目标是先跑通一条完整的调查链路：

接收调查任务 → Agent 分析 → 调用数据工具 → 收集证据 → 验证证据 → 输出调查结论 → 保存调查记录。

## 二、核心设计原则

必须遵循以下原则：

1. 不使用任何 Agent 框架。禁止使用 LangGraph、LangChain、Pydantic AI、CrewAI、AutoGen 等框架。
2. 使用 Python 作为主要开发语言。
3. 自己实现最基本的 Agent Loop，即模型调用、工具调用、工具结果返回和循环执行。
4. 将 Agent Runtime、调查业务逻辑、数据访问、证据管理和 LLM Provider 分离。
5. 以证据为中心，而不是以生成调查报告为中心。
6. 重要事实必须经过确定性验证，不能直接相信 LLM 生成的描述。
7. 调查业务逻辑不能依赖特定模型供应商或 Agent 框架。
8. 第一版尽可能简单，不要提前引入分布式架构、多 Agent、复杂工作流或不必要的基础设施。

## 三、系统架构

系统至少包含以下五个核心模块。

### 1. Agent Runtime：Agent 运行时

负责管理 Agent 的执行循环。

需要实现：

- 将调查上下文和可用工具定义发送给 LLM。
- 接收模型返回结果。
- 识别模型提出的工具调用请求。
- 根据工具名称和参数执行对应的 Python 函数。
- 将工具执行结果返回给 LLM。
- 继续执行，直到模型给出最终结果。
- 限制最大执行轮数、执行时间和 Token 预算。
- 处理无效工具调用、参数错误、模型 API 错误和工具执行异常。

必须支持一次模型响应包含多个工具调用的情况（如果所选模型 API 支持）。

Agent Loop 不应包含任何 AML 专属业务逻辑。

定义一个简单的 LLM Provider 接口，未来可以更换不同的模型供应商。

不要为了抽象而建立复杂的 Provider 框架。

### 2. Investigation Domain：调查业务领域

将一次调查定义为独立的业务对象。

每次调查至少包含：

- Investigation ID
- Customer ID
- Alert ID
- 原始 ML Risk Score
- 原始模型提供的 Feature Names 和 Values
- 调查状态
- 创建时间和更新时间
- Agent 执行元数据
- 最终调查结论

调查状态至少包括：

- CREATED：已创建
- RUNNING：正在调查
- COMPLETED：调查完成
- FAILED：调查失败
- NEEDS_REVIEW：需要人工复核

必须将业务调查状态与 LLM 对话状态分开。

LLM Session 负责记录模型交互和工具调用；Investigation State 负责记录业务调查进度、证据和最终结论。

两者不能混为一谈。

### 3. Tool System：工具系统

实现一个简单的 Tool Registry。

每个工具需要定义：

- 工具名称
- 工具描述
- 输入参数 JSON Schema
- 对应的 Python 执行函数
- 执行超时和必要的限制

LLM 只能调用注册过的工具。

第一版提供以下示例工具：

1. `get_customer_profile`：获取客户基本信息。
2. `get_customer_transactions`：查询客户交易记录。
3. `get_transaction_details`：查询具体交易详情。
4. `get_counterparty_profile`：查询交易对手方信息。
5. `get_related_transactions`：查询关联交易。
6. `get_customer_kyc_information`：查询客户 KYC 信息。

初期使用 Mock Data 或本地 SQLite 数据库即可。

禁止实现不受限制的自然语言转 SQL 执行功能。

所有数据访问必须通过独立的 Repository 或 Data Service 层完成，以便未来替换为 BigQuery 或企业内部数据库。

工具必须校验输入参数，限制查询范围、返回行数和执行时间。

### 4. Evidence Management：证据管理

这是系统最重要的模块之一。

Agent 在调查过程中发现重要信息时，应该能够将其登记为 Evidence。

每条证据至少包含：

- Evidence ID
- Investigation ID
- Evidence Type
- Description
- Source Tool
- Source Record IDs
- Relevant Timestamps
- Structured Evidence Payload
- Supporting / Contradicting Classification
- Verification Status

证据必须独立于 LLM 对话历史保存。

需要实现一个确定性的证据验证机制。

例如：

如果 Agent 声称某笔交易在特定日期发生，金额为某个数值，系统必须通过原始交易数据核验交易 ID、金额和日期，而不是直接接受模型生成的描述。

LLM 不得直接修改已经通过验证的证据记录。

证据应当能够区分：

- SUPPORTING：支持原始异常假设。
- CONTRADICTING：反驳原始异常假设。
- NEUTRAL：中性信息，不能直接支持或反驳假设。

如果证据尚未核验，应明确标记为 UNVERIFIED，而不是默认为 VERIFIED。

### 5. Structured Findings：结构化调查结论

最终调查结果必须符合预先定义的 Schema。

至少包括：

- Investigation Status
- Investigated Features
- Supporting Evidence
- Contradicting Evidence
- Data Completeness Assessment
- Unresolved Questions
- Investigation Summary
- Recommended Next Action

针对每个被调查的 Feature，需要给出以下结论之一：

- SUPPORTS：证据支持原始异常假设。
- CONTRADICTS：证据反驳原始异常假设。
- PARTIALLY_SUPPORTS：证据部分支持原始异常假设。
- INCONCLUSIVE：现有证据不足以得出结论。

不要让 LLM 自由创造任意数值特征或概率。

不要在当前阶段实现 False Positive Probability Model。

## 四、Agent 调查执行流程

实现以下基本调查流程：

1. 接收调查请求，包括 Customer ID、Alert ID、ML Risk Score 和相关模型 Feature。
2. 创建 Investigation 业务记录。
3. 加载初始客户上下文。
4. 将调查上下文和可用工具发送给 LLM。
5. Agent 根据需要自主调用工具。
6. 收集工具返回的数据和调查证据。
7. 对重要事实进行确定性验证。
8. 将已经收集的证据返回给 Agent，允许其继续调查。
9. 当 Agent 给出最终结果、执行预算耗尽或发生不可恢复错误时，结束调查。
10. 校验最终结构化调查结果。
11. 保存 Investigation、Evidence 和执行元数据。

Agent 必须同时寻找支持性证据和反证。

不要预设原始 ML 模型的判断一定正确，也不要引导 Agent 只寻找能够证明客户存在异常的证据。

调查过程中应允许 Agent 判断现有数据不足，并明确提出尚未解决的问题。

## 五、数据持久化

第一版使用 SQLite。

至少建立以下数据表：

- `investigations`
- `evidence`
- `tool_executions`
- `investigation_findings`

保存足够的信息，以便未来审计、复核和重现调查过程。

存储接口应与 SQLite 的具体实现分离。

不需要引入独立数据库服务器、消息队列或分布式基础设施。

## 六、可观测性与审计

记录以下信息：

- LLM 请求和响应（需要考虑敏感数据保护）。
- Tool Calls 及其参数。
- Tool 执行结果。
- 执行时间和持续时间。
- 错误和重试情况。
- Token Usage（如果模型 API 提供）。
- Investigation 生命周期状态变化。

每次工具执行都必须有独立 ID，并关联对应的 Investigation ID。

不得记录 API Key、密码等秘密信息，也不能无控制地记录敏感客户数据。

日志设计应当支持未来调查员复核和问题追踪。

## 七、测试要求

必须提供自动化测试，至少覆盖：

1. Agent Loop 基本执行。
2. 连续多次工具调用。
3. 工具参数校验。
4. 工具执行异常处理。
5. 最大执行轮数限制。
6. Investigation 持久化。
7. Evidence 登记。
8. Evidence 确定性验证。
9. Structured Findings Schema 校验。
10. 调查失败时的安全终止和状态处理。

单元测试必须使用 Mock LLM Response，不得依赖真实 API Key。

至少提供一个使用 Mock AML 数据的端到端调查示例。

## 八、建议项目结构

采用简单、模块化的目录结构。可以根据实际情况调整，但需要说明调整原因。

```text
investigation/
├── runtime/
│   ├── agent_loop.py
│   ├── llm_provider.py
│   ├── tool_registry.py
│   └── execution_context.py
├── domain/
│   ├── investigation.py
│   ├── evidence.py
│   ├── findings.py
│   └── enums.py
├── tools/
│   ├── customer_tools.py
│   ├── transaction_tools.py
│   └── kyc_tools.py
├── data/
│   ├── repository.py
│   ├── sqlite_repository.py
│   └── mock_data.py
├── services/
│   ├── investigation_service.py
│   └── evidence_verifier.py
├── tests/
├── examples/
│   └── run_investigation.py
├── config.py
├── main.py
└── README.md
```

## 九、技术约束

- Python 3.11 或更高版本。
- 能使用标准库实现的功能，优先使用标准库。
- 可以使用 Pydantic 进行数据结构和输入输出校验，但禁止使用 Pydantic AI。
- 可以使用特定模型供应商的官方 SDK，但必须封装在 LLM Provider 接口后面。
- 禁止引入 LangGraph、LangChain 等 Agent 编排框架。
- 不实现多 Agent 协作。
- 不实现自动关闭 Case 或自动判定 False Positive。
- 不实现 Feature Store 或 Meta-Model。
- 不实现不受限制的 SQL 生成。
- 不要为了未来可能出现的需求提前设计复杂抽象。

## 十、最终交付内容

完成后提供：

1. 可以实际运行的 Python 项目。
2. 完整的 README，包括环境配置、安装和运行说明。
3. 架构说明及各模块职责。
4. 使用 Mock AML 数据的调查示例。
5. 自动化测试。
6. 一份示例结构化调查结果。
7. 重要设计决策和当前系统限制的说明。

## 十一、执行方式

开始开发之前：

1. 检查当前仓库结构和开发环境。
2. 检查已有 LLM API、依赖和数据访问条件。
3. 提出简洁的实施计划。
4. 指出可能影响架构的关键假设。

然后分阶段实现，不要只输出架构方案，必须交付实际可运行的代码。

实现完成后：

1. 运行全部自动化测试。
2. 执行端到端调查示例。
3. 修复发现的问题。
4. 汇报已实现的功能、尚未完成的内容及运行方法。

如果遇到不确定的设计问题，优先采用满足当前需求的最简单实现。不要因为假设未来可能需要某种功能，就引入额外的框架或复杂抽象。

**最终验收标准：能够通过一个 Python 调用，提交一个 AML Alert 调查请求，让 Agent 自主调用多个数据工具、收集并验证证据，最后生成结构化调查结果，并将整个过程持久化到 SQLite。**
