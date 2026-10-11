# CarryScope OLP Monitor P0

OLP Monitor 是独立核验层，不是 Variational 官方数据镜像。运行时来源分为
`ONCHAIN_VERIFIED`、`OFFICIAL_API`、`DERIVED` 和 `EXPERIMENTAL`。

## 配置

必须配置：

```env
ARBITRUM_RPC_URL=https://...
ARBITRUM_MULTICALL3_ADDRESS=0xca11bde05977b3631167028862be2a173976ca11
VARIATIONAL_STATS_API_BASE=https://omni-client-api.prod.ap-northeast-1.variational.io
DATABASE_URL=postgresql+psycopg://carryscope_readonly:...@postgres:5432/carryscope
DATABASE_INGEST_URL=postgresql+psycopg://carryscope_ingest:...@postgres:5432/carryscope
OLP_DATA_SCOPE=core
OLP_POOL_BALANCE_HISTORY_ENABLED=false
NEXT_PUBLIC_OLP_MONITOR_ENABLED=false
```

公共 RPC 的 Pool Multicall 默认逐批轻微错峰，并在单批失败时进行有限指数退避重试；
可通过 `OLP_MULTICALL_BATCH_ATTEMPTS`、`OLP_MULTICALL_RETRY_BASE_SECONDS` 和
`OLP_MULTICALL_BATCH_PAUSE_SECONDS` 调整。任何批次最终失败时，整轮仍标记为
`INCOMPLETE`，不会发布部分 TVL，也不会用零值填补。

公共 RPC 可能无法稳定完成约 2 亿区块的历史日志回填。RPC 限流或缺少历史
`eth_getLogs` 能力时，保留 `NEXT_PUBLIC_OLP_MONITOR_ENABLED=false`，不得改用
未经核验的第三方快照冒充链上验证。

## 初始化与运行

```bash
alembic upgrade head
carryscope olp logs
carryscope olp pool-created
carryscope olp protocol-events
carryscope olp pool-returns
carryscope olp user-deposits
carryscope olp reconcile
carryscope olp balances
carryscope olp stats
carryscope olp listings
carryscope olp aggregate
```

`logs` 仅保留为兼容入口。生产环境使用 `OLP_DATA_SCOPE=core`，只保留
`PoolCreated`、`OLPToPoolTransfer`、Pool → Core OLP 原生 USDC 回流、普通
`depositUSDC` 用户侧入金证据、相关 reconciliation、余额快照和官方统计。
`receipt-flows` 固定返回 `DISABLED_CORE_SCOPE`，不再采集无边界的全量用户侧
receipt；普通入金由独立的有界 `user-deposits` 任务核验。

`pool-created`、`protocol-events` 和 `pool-returns` 使用独立任务；`reconcile`
有界处理 OLP 注资对账。所有流使用独立
checkpoint 和 PostgreSQL advisory lock，重复容器不会同时推进同一流。
区块头与交易 receipt 使用有界 JSON-RPC batch；上游拒绝批量请求时自动二分，
最终回退为单请求，不以部分响应推进 checkpoint。
Arbitrum 日志自带 `blockTimestamp` 与 `blockHash` 时直接复用，只有字段缺失才读取
区块头，避免为同一批事件产生数百个冗余 RPC 请求。
`protocol_events` 在 Core Ledger 模式仅查询 `OLPToPoolTransfer`，并限制为每段
5,000 区块；其他日志流仍可动态增长到全局上限。
`user-deposits` 只扫描近期 `Deposited` topic，批量读取对应交易，并仅对
`depositUSDC` 候选读取 receipt。入金只有在调用参数 sender、Pool 已注册参与方、
Pool UUID 与同交易原生 USDC Transfer 全部一致时才归为已核验用户侧入金。
`tx.from` 只保存为 relayer 审计字段，不用于判断用户身份。证据滚动保留 35 天，
日聚合保留 100 个完整 UTC 日。
`balances` 只在 Pool registry 追到 safe head 后将快照标记为 `COMPLETE`；任何
Multicall 子批失败都会把整轮标为 `INCOMPLETE`，不会发布部分 TVL 或零值。
全量 Pool balance 固定为每小时一次；快照先批量读取链上余额，再一次性预载
`pool_current_balances`，只有余额变化时才追加历史并更新 current 行，避免每轮
18.8 万次逐行查询和无变化写入。
公开 TVL、Core OLP、官方 TVL 与 Pool 数量统一引用同一轮完整 Pool 快照的
`captured_at`、区块号和 expected count。快照完成后新发现的 Pool 只计入
`pending_pool_balance_count`，不会提前混入旧时点的 TVL 或快照 Pool 数。

生产 systemd 频率：PoolCreated 每分钟；`protocol_events` 每 10 分钟；
`pool_returns` 与它错开 5 分钟；reconcile 每五分钟；wallet/Pool 每小时；官方
stats 每分钟；普通用户入金在每日 00:02 UTC 采集、00:12 失败重试；完整 listing
历史和聚合每小时。单轮日志最多推进 12 个 chunk。

## 数据口径

- Verified TVL = 同一完整快照中所有已发现 Settlement Pool 的原生 USDC 余额之和。
- Core OLP Vault 作为独立链上余额展示，不进入 Verified TVL；Treasury 与 hedging wallet 同样不进入该口径。
- Net Pool Deployment = Core OLP → Pools - Pools → Core OLP；它不是盈亏。
- Implied OLP Exposure = Short OI - Long OI；它不是可观察的外部对冲仓位。
- Vault / Gross Implied Exposure 只用于研究语境，不是偿付率或资本充足率。
- 已核验用户存入（昨日）= 上一完整 UTC 日内，经成功 `depositUSDC` 调用、Pool
  参与方关系和一笔金额完全一致的原生 USDC Transfer 共同确认的普通用户侧入金。
  该指标不包含 Atomic、Batch 或其他尚未逐笔对账的渠道；覆盖不完整时显示
  `N/A/PARTIAL`，不得以 0 代替。
- EVM hedging wallet 标签来自 DefiLlama，可信度 `medium`，显示为
  `Identified Hedging Wallet`，不得称作官方 Variational 钱包。
- `DepositedAtomic`、`BatchDepositedAtomic`、非 `depositUSDC` 的普通 Deposit、
  Withdrawal、`OtherPartyAdded` 与无边界 counterparty receipt flows 不属于当前
  用户入金指标覆盖范围。

## 发布门禁

保持导航关闭，直到：

1. `pool_created`、`protocol_events`、`pool_returns`、`user_deposits` checkpoint
   全部 `CAUGHT_UP`；
   `receipt_flows` 必须为 `DISABLED_CORE_SCOPE`，且不进入进度或门禁分母。
2. Factory 日志唯一 Pool 数与数据库一致。
3. 最新 Pool snapshot 为 `COMPLETE` 且 expected/observed 数相同。
4. 各随机抽取 20 个 PoolCreated、OLPToPoolTransfer、Pool → Core Transfer 与
   Arbiscan 的地址、UUID、交易及 raw USDC 完全一致。
5. `/api/v1/data-health` 的 OLP publication gate 达到
   `READY_FOR_TEST_PUBLICATION`，且验收证据真实记录为 `PASS`。

启用时只修改 `NEXT_PUBLIC_OLP_MONITOR_ENABLED=true` 并重建 Web；不要修改或
回填历史研究结论。

## P0 未实现

- 公开 Hedging Tab 与外部目的地标签。
- Solana hedging wallet。
- authenticated Quote/RFQ 解析及按市场资本注入。
- Expected Hedge、Hedge Completion 或 Stress Index。

这些功能没有机器可读证据时保持不可见，不返回推测值。
