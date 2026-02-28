# 文档与代码一致性核对清单（待你勾选）

说明：请在你选择的项里把 `[ ]` 改成 `[x]`。
我会在你勾选后读取本文件，并按你的选择统一修改代码/文档。

## 1) 每个 risk_label 工具数量
- [ ] 按代码改文档：PRD/README 改为“当前每个 label 为 4-5 个核心工具”
- [x] 按文档改代码：补齐到接近 10 个工具/label（含注册表与实现）

## 2) Profiler 字段范围
- [ ] 按代码改文档：下调 FR-2，改为当前已实现画像字段
- [x] 按文档改代码：补齐近7/30天、最大单日、Top1占比、baseline deviation、统一格式

## 3) Free SQL 执行方式
- [x] 按代码改文档：改为“严格校验 + 受限拼接执行”
- [ ] 按文档改代码：改为真正参数化执行 where 模式

## 4) `satisfied=true` 停止语义
- [ ] 按代码改文档：停止由 controller 判定，planner finalize 可被拒绝
- [x] 按文档改代码：实现 `satisfied=true` 直接停止（或明确定义优先级）

## 5) 无 API Key 时“手工 JSON”
- [x] 按代码改文档：删除“手工输入 JSON”表述，仅保留 mock
- [ ] 按文档改代码：增加 CLI 手工 JSON planner 输入模式

## 6) 抽样是否读取 patterns 文件
- [x] 按代码改文档：描述为“基于交易统计随机抽样”
- [ ] 按文档改代码：实现读取 `HI-Large_Patterns.txt` 的分层抽样

## 7) 抽样脚本命令参数
- [x] 按代码改文档：示例命令改为当前参数（`--max-export-scan-rows` 等）
- [ ] 按文档改代码：兼容旧参数 `--max-rows-per-customer`

## 8) Summary 是否用“全部消息”
- [x] 按代码改文档：改为“使用最近 N 条消息（当前 12 条）+ observations”
- [ ] 按文档改代码：summary 输入改为全量消息

## 9) AGENTS.md 的 state 描述
- [x] 按代码改文档：更新 AGENTS，补齐当前 state 字段
- [ ] 按文档改代码：收缩 state 到 AGENTS 当前最小描述

## 10) AGENTS.md 的 SQL 模板列表
- [x] 按代码改文档：补上 `structuring_burst.sql`
- [ ] 按文档改代码：移除 `structuring_burst.sql`（不建议）

## 可选：统一策略（如果你不想逐条选）
- [ ] 统一“文档对齐代码”（最小改动，尽快一致）
- [ ] 统一“代码对齐文档”（功能扩展更多，工作量更大）
