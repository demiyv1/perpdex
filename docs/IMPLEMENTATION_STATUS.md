# Phase 0–H Implementation Status

本文记录代码能力，不代表生产验证结论。

| Phase | 已落地 | 尚待真实环境验证 |
|---|---|---|
| 0 | 初始审计、ADR、发布状态、验证模板 | VPS、数据库与 provider 事实 |
| A | monorepo、配置 guard、SQLAlchemy schema、Alembic、角色、健康检查、日志边界、备份/恢复脚本、CI | PostgreSQL 权限和持久化实测 |
| B | Variational 官方公开适配器、PostgreSQL 唯一分钟快照、单次全市场 OI、跨进程 advisory lock、60 秒开仓刷新闸门、进程限速、429 退避、官方 Swap Markdown 自动核验、24 小时复核、版本化时段证据、冻结 fixture、四类采集命令、确定性 ID、契约型 fingerprint、append-only raw、小时 observation、失败 run 独立事务审计 | TradeXYZ 分页与 watermark |
| C | canonical asset、market registry、mapping/audit schema、公开筛选和 Data Health | 人工映射审批与真实候选评分 |
| D | Decimal 双边 OI、净敞口方向/netting/L2/execution/funding/carry/all-in/advantage、funding fail-closed、evidence API、Methodology | 真实 funding 方向证据 |
| E | 中文深色响应式看板、Markets 真实资产/Swap 双视图、独立 Long/Short OI 列、净敞口方向、自动核验时段来源、60 秒刷新、Listings、Data Health、Methodology、只读 API、ETag、cursor | 跨浏览器 E2E |
| F | Listing cohort 数据模型；长期实验 V3 以 PostgreSQL 分钟快照计算 readiness，快照超过 60 秒才在共享锁内刷新，分离 Variational OPEN 与 TradeXYZ AVAILABLE，具备 PRESTART_CAPTURE、真实任务运行记录、四腿相同底层数量原子开仓、60 秒同窗证据、append-only 成本事件、数据缺口暂停、小时估值与每日核对；Swap 融资仍由独立浏览器可见值采集链路提供 | 首个生产四腿开仓及 applied 融资结算证据 |
| F1 | 独立 reconciliation evaluator、USD 0.01 门槛、三类证据门槛、systemd 前置阻断 | 全部 MUST 真实执行 |
| G | Rolling 页面、调度身份、00:05 UTC timer、eligibility/reliability 逻辑和不可变 final schema | F1 通过后的真实 cohort 运行 |
| H | Compose、Caddy、systemd timers、Ubuntu、备份、隔离恢复、CI、安全扫描与回滚 runbook | VPS、Cloudflare、恢复演练、安全审查、24–72h soak |

生产发布结论固定为 `BLOCKED`，直到 `docs/validation/RELEASE_STATUS.md` 中所有生产 MUST 门禁均有可复现的 `PASS` 证据。

## Swap 长期成本实验 V2

- 定时任务不再固定输出 `writes: 0`；每次运行写入独立 `experiment_job_runs`，预采集状态写入 `experiment_readiness_snapshots`。
- TradeXYZ mapping、HIP-3 growth mode、deployer fee scale、零折扣 taker fee 均从官方 metadata 形成版本化证据。
- 四腿使用同一标准化底层数量；目标敞口为每腿 USD 1M，实际杠杆 1x，2x 仅作为配置上限。
- `cashflow_usd > 0` 表示账户收到，`cost_usd = -cashflow_usd`；Variational 独立 Long/Short rate 不再经过通用 Short 反转。
- 入场 PnL 以 reference mark 为基准，spread/slippage 只单独扣除一次。
- PRESTART_CAPTURE 不创建正式仓位；融资来源、方向语义、费用、同步行情和 L2 任一不完整时保持阻断。
- 累计曲线仅作展示；研究判断使用重叠完整日的成本增量，30 日开放初步统计，90 日且覆盖率至少 95% 才允许平台稳定性比较。
- Variational Swap 融资按官方收盘时点拆分为独立日任务：周一至周五 `17:05 America/New_York` 抓取一次，事件周期固定为 86,400 秒；周末不生成额外请求，三倍或节假日调整只采用官方事件原值。TradeXYZ 继续按小时增量同步。
