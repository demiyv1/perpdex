# Swap 长期成本实验 V3 部署记录

部署验证时间：2026-09-14 19:27–19:40（Asia/Shanghai）

## 修复结论

- ET 继续由 `America/New_York` 和系统时区数据库换算；没有改成固定 UTC 偏移。
- `experiment-open` 每轮只拉取一次 Variational 全市场和一次 TradeXYZ 全市场上下文，并为全部 Swap 复用。
- 小时 observation 只保留为研究历史和血缘，不再决定当前开仓状态。
- readiness 计算版本升级为 `long-hold-v3`；V2 记录未删除、未覆盖、未回算。
- TradeXYZ 只标记 `AVAILABLE | UNAVAILABLE | UNKNOWN`，不再使用误导性的“两市场均开市”。

## 生产验证

| 检查 | 结果 | 证据摘要 |
|---|---|---|
| observation 外键顺序 | PASS | 连续两次各写入 553 行；新 schema 先落库，变更事件外键完整，孤立引用为 0 |
| 契约型 schema fingerprint | PASS | 两次响应 fingerprint 均为 `480fdd6d8ce0978cebce4ffb4169058947444d6e3ebbe0d39c3abf44a6bd1bc9`，第二次未新增版本 |
| systemd observation 执行 | PASS | `carryscope-job@observation.service` 返回 `COMPLETE`，写入 553 行，服务结果为 success |
| 当前 Variational 状态 | PASS | 6 个 Swap 在核验时均为 `OPEN / STANDARD_HOURS_WITH_FRESH_QUOTE`，同时记录 UTC、ET、quote time 与 age |
| 当前 TradeXYZ 状态 | PASS | 6 个映射市场均为 `AVAILABLE`，统一记录本轮 context 获取时间 |
| 全市场请求复用 | PASS | 每个 open 周期 `variational_upstream_requests=1`、`tradexyz_context_requests=1` |
| 融资硬闸门 | PASS | 6 个候选均保持 `WAITING_VARIATIONAL_RATE_SOURCE`；L2 证据为 `NOT_TESTED` |
| 正式持仓不误建 | PASS | production cohort=0、legs=0、cost events=0 |
| 定时任务生产 Compose 一致性 | PASS | systemd 共用生产覆盖配置；19:37 自动 open 周期完成且 PostgreSQL 启动时间未变化 |
| 下一次小时 observation 自动触发 | NOT_TESTED | 定时器已启用；本次部署窗口内尚未到下一计划时点，手动触发同一 service 路径已通过 |

## 当前门禁状态

```text
Variational schedule / fresh quote: PASS
TradeXYZ context / mapping / fee: PASS
Current entry window: PASS
Variational bilateral funding source: FAIL (HTTP 403)
Funding direction semantics: NOT_TESTED
Same-window L2 execution: NOT_TESTED
Formal four-leg position: NOT_TESTED
```

因此当前 `PRESTART_CAPTURE` 是预期的安全状态，不是开市时区错误。融资来源和方向语义未形成真实证据前，系统不会请求开仓 L2，也不会创建或补录历史持仓。

## Variational 日融资同步升级

- 官方 Swap 文档确认融资在市场每日收盘 `17:00 ET（周一至周五）`应用。
- 系统在 `17:05 America/New_York` 运行独立 `experiment-variational-funding`，自动处理 EST/EDT；缓存调整为 86,400 秒。
- `experiment-funding` 现在只负责 TradeXYZ 小时资金事件，不再每小时请求 Variational。
- 周末不请求；周五事件保持有效至周一下一同步窗口。三倍周末费率及节假日调整直接记录官方字段，不自行推导。
- 页面显示统一同步时点和下一次 UTC 同步时间；接口仍为 403 时只留下每日一次失败证据，不写入零费率。

生产验证：`experiment-variational-funding` 返回 `cadence=DAILY_AT_MARKET_CLOSE`、`source_captures=6`，因 Cloudflare 403 为 `PARTIAL`；紧接着运行的 `experiment-funding` 返回 `cadence=HOURLY`、`source_captures=0` 和 `COMPLETE`，证明小时任务已不再请求 Variational。两次任务前后 PostgreSQL 启动时间一致，正式 cohort、legs 和 cost events 仍为 `0 / 0 / 0`。
