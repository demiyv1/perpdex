# 价值捕获与新 UI 交接（2026-09-22）

采用当前协议研究台 UI。开发分支为 `codex/buyback-live-pipeline`，推送供共同维护，不自动部署。创建 PR 前仍需核实当前稳定生产备份。

## 指标与分工

共同目标：每 1B USD 成交最终产生的实际价值捕获 = 同一 UTC 时间窗内实际捕获金额 ÷ 匹配成交量 × 1,000,000,000。保留支付币种（USDC / USDT），部分采集或缺少分母时留空；不把协议收入、承诺回购预算或金库余额等同实际回购。

- 本分支：新 UI、四平台独立页面、30 日曲线、日期覆盖联动、CSV、HYPE/Aster 实际回购证据及日汇总、Lighter 缺口状态。
- 仓库维护者：VAR 复合价值捕获的定义、数据与计算。当前保留金库余额/变化观察，撤下原先差值除成交量的估算。
- 尚未完成：HYPE/Aster 同窗口成交量核验；Lighter 官方成交授权。对应每 1B 结果均为空，不宣称已完成多平台指标。

## VAR 接口边界

现有 `GET /api/v1/value-capture` 与 `packages/py/carryscope/value_capture.py` 输出保持兼容：VAR 的 `kind=TREASURY_CHANGE`，`capture` 仍是金库变化（不是复合捕获金额），`balance` 为金库余额，`per_billion=null`，`reason=VAR_COMPOSITE_PENDING`。前端已显示待接入。

复合模型应明确各组成项、正负项及去重规则、UTC 窗口、计价币种、来源证据、完整度、模型版本；接入时使用独立复合捕获字段/类型，不能直接把金库变化字段改成另一种含义。归一化需采用同一时间窗的合格成交量；缺失不能填零。新模型接入前不预设计算公式。

## 运行与合并

参照 VALUE_CAPTURE_PROTOTYPE.md 和 BUYBACK_PIPELINE.md。后端 BUYBACKS_ENABLED=true，前端构建 NEXT_PUBLIC_BUYBACKS_ENABLED=true。新增证据表需要 0013_buyback_evidence 迁移，生产管理员在备份、审核和兼容检查后操作。本次不修改生产、main 或其他协作者分支。

本分支还包含先前已完成的历史序列/有效成本账本修复，见 DATA_INTEGRITY.md；审阅时一并确认，不能把这次 push 当作纯 CSS 发布。
