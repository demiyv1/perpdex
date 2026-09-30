# 直连源码与业务核验

时间：2026-09-22 00:07–00:12 左右，北京时间。只读 SSH，未修改服务器、未读 .env、未启动任务或运行生产测试。

## 更正此前权限判断

auditor 普通用户可以读取 /opt/carryscope 下源码、文档、迁移、测试和调度脚本，可访问 127.0.0.1:8000 业务 API。sudo 白名单不是全部只读权限边界。此前未检查普通读取能力便声称只能看运维摘要，不准确。

系统 journal 明确提示无权查看其他用户和系统日志；未尝试绕过。数据库业务读取通过已有 API 和 repository SQL 路径核验，没有获取数据库密码或执行直接 SQL。

## 当前实际进度

| 功能 | 直接观察 | 结论 |
|---|---|---|
| 真实市场采集 | data-health: live，observation PASS，最新成功 16:02 UTC；6 个 Swap 时段映射均通过 | 已有持续市场数据链路 |
| 长期成本实验 | long-hold 接口返回 UKOILP、US100S、US500S、USOILP、XAGS、XAUS 六项 ACTIVE | 跨 Variational / TradeXYZ 模拟研究已运行，不是真实交易 |
| 实验启动 | 记录为 9 月 14–15 日 UTC；sample_size 7–8；comparison_allowed/conclusion_allowed 均 false | 已积累早期数据，尚不允许平台优劣结论 |
| 融资来源 | 六项均含 HTTP source capture、LATEST_APPLIED、独立 Long/Short rates 或 points | 不能再把历史 403 当成当前未解决事实 |
| 实验任务 | health overall PASS；小时融资、估值、发现、开仓检查、核对等 COMPLETE | 系统自报任务健康；不等于独立验证算法全部正确 |
| OLP | 188376 个池；回填 76.05%；pool_created 已追平，pool_returns 66.04%，protocol_events 62.12% | 已有链上索引和余额快照，但历史尚未完整 |
| OLP 发布 | BACKFILLING / INCOMPLETE，未解决异常计数 4、异常行数 6 | 不应公开解释为完整审计或将 TVL 差异直接定性为资金问题 |
| 总览 | summary 多项 null，verified_mappings=0，派生摘要未提供 | 与实验模块的六个已映射资产存在口径分离，需要统一说明 |
| 通用资金费率 | funding/status 返回 SINGLE_RATE_AMBIGUOUS、PAUSED | 不同于已接通的 Swap 双向融资实验，不能混为同一链路 |
| 回购模块 | 对主要 Python 模块、前端组件、迁移检索 buyback/repurchase/回购无匹配 | 当前未发现已实现模块；不代表穷尽全服务器 |

## 样本：UKOILP

API 返回 4 条持仓腿（两平台各 Long/Short）、352 条成本事件的分页元数据、672 条四腿估值序列记录。这些数量不代表独立日期或真实成交数量。

- Variational Short：数量 9758，最新 points=-0.395077；现金流 -3855.161366，成本 +3855.161366。数量乘点数的算术复算一致。
- TradeXYZ Long 入场费：成交名义 987673.3477 × 0.00009 = 88.890601293，事件按精度显示 88.89060129，一致。
- 入场相对 mark 成本：(101.216780866980938717−101.97)×9758 ≈ -7349.9123，与账本一致。负值表示相对该参考价的有利成交，不直接等于套利收益；参考价同步性仍需核验。

这是字段和算术抽查，未独立回放历史订单簿，也未证明每个上游事件完整真实。

## 新发现的核验重点

### 1. 历史序列中资金成本与总成本存在不一致样本

UKOILP TradeXYZ Long 在 2026-09-14T19:00:18Z 的序列：cumulative_cost_usd=-7261.02169871，等于入场执行成本；同时 cumulative_funding_cost_usd=-456.49092720。如果二者声称同一事件截止口径，总成本应纳入这项融资。

源码 repository.py:1228 起的 long_hold_series 读取历史 row.values，同时按当前有效融资事件重算截至历史时点的 cumulative_funding_cost_usd，但不重算历史总成本及 equity。这可能导致回填/修订后的融资分项与冻结历史快照不一致。需要明确采用“当时已知”还是“事后修订”口径，并一致输出所有字段。尚未修改。

### 2. 总览的 swap_count 字段实际数的是全部注册市场

repository.py:626 起 summary 对 MarketRegistry 无类型筛选计数，在线返回 553；data-health classified_swaps=6。若页面直接将 swap_count 展示为 Swap 数量会误导。需追前端显示再修复命名或过滤。

### 3. 文档明显落后于在线实现

README 仍写 HTTP 403、开仓阻断；较新融资记录和在线 API 已有真实采集与 ACTIVE 模拟实验。不能继续依赖旧 README 判断进度。需要当前状态文档与历史审计记录分开。

### 4. 失败任务需要拆开判断

- rolling-create：run-job.sh 明确先运行 F1 校验，默认模板全部 NOT_TESTED；systemctl 显示退出码 2，与主动阻断机制相容。尚未读取有效环境中的 F1_MANIFEST 或失败日志，不能宣称已完全证明根因。
- funding-sync：00:01:10 仍退出码 1。代码表明属于通用 TradeXYZ funding-history 路径，不是专用 experiment-variational-funding。日志无读取权限，根因未确认。
- VAR 专用融资：timer 为纽约交易日 17:05 起的有界重试，API 最新 applied 是周五、下次周一 21:05 UTC。周末间隔与调度一致，不是已确认采集故障。

## 对方案的调整

保留现有六资产四腿实验、事件账本、修订血缘和 OLP 索引。第一优先级从“证明有没有真实数据”前移到“统一历史计算与证据口径、清楚表达各模块状态”；让 OLP 回填继续完成并对账。回购模块以独立新功能接入，评估复用现有数据来源、版本、幂等和健康检查设计，避免另起一套重复基础设施。

未完成事项：上游历史事件独立复核、订单簿同步性、完整业务代码审计、失败任务日志、前端实际渲染与数据口径对应、备份恢复验证。当前进度足以修正总体规划，但不能称为全系统审计通过。
