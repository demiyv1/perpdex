# Variational Swap HTTP 融资源与本地模拟结算

## 2026-09-14 UTC 实时证据

- VPS 对公开 `/metadata/stats` 请求返回 HTTP 200，553 个 listings；US100S mark、1M quote 与双边 OI 均可解析。
- 页面内部只读 `/api/funding/swap?underlying=US100S` 使用默认 python-httpx User-Agent 时被 Cloudflare challenge 返回 403。
- 使用诚实标识 `CarryScope/0.1 (+https://varscope.xyz/methodology)` 请求时返回 HTTP 200 JSON，不伪装成 Chrome，也不使用挑战 Cookie。
- 响应包含 `latest_applied` 与 `upcoming`。当前指数/金属使用 `basis=rates` 与 `long_rate/short_rate`；原油使用 `basis=points` 与 `long_points/short_points`。已应用的原油事件带 `close_price`，当前指数/金属事件没有该字段。
- 实测 upcoming `long_rate=-0.0462`、`short_rate=0.0262` 与页面 Long Pay 4.62% APR、Short Receive 2.62% APR 及 0.0128%/0.0073% 日显示值一致。由此验证 API 符号是持仓方现金流方向，换算为 `position_notional_usd * signed_annual_rate / 360`。

该接口不是公开 API 文档列出的 `/metadata/stats`，因此按版本化契约严格校验并保留失败闸门。新增或删除字段、方向不一致、非法 Decimal 或时间异常均停止结算。

## 计算和证据

- 计算版本：`long-hold-v4`。
- Long/Short 使用各自字段，不反转 Short，不使用 metadata 的单一 funding_rate。
- signed cashflow 为正表示模拟账户收取，负表示支付；正成本等于 `-signed_cashflow`。
- `rates`：API 符号表示持仓方现金流，按 `position_notional_usd × signed_annual_rate ÷ 360` 结算。
- `points`：API 符号同样表示持仓方现金流；正数为收取、负数为支付，按 `fixed_position_quantity × directional_points` 结算；不再除以 360，也不依赖结算价格才能算出金额。该语义使用 `variational-points-cashflow-v2`，替代旧版误将正点数当作成本的事件。
- API 已包含闭市多日调整，不在本地再乘三。
- `rates` 若 API 未返回 close_price，使用 apply_time 前后 600 秒内、append-only Variational observation 的 mark；保存 observation id、价格时间和 basis。没有时点附近价格时写 DATA_GAP、暂停 cohort，不使用当前价格回填历史。
- `points` 可保存 close_price 和 notional 作为审计上下文，但金额只由固定数量和官方方向 points 决定。
- 股息和其他 cash adjustment 不在本版本估算。

## 重试

- 单次任务最多 3 次：基础间隔 5 秒指数退避，上限 60 秒，遵循 Retry-After 并加入小幅 jitter。
- 403、429、500、502、503、504 可重试；重定向、schema 错误与非法数据 fail closed。
- 第一个全局来源失败后同批其他 ticker 不继续访问，只记录明确失败状态。
- systemd 在工作日 17:05、17:20、17:35、17:50 ET 运行；最新 applied 已覆盖当前窗口后，其余运行从 PostgreSQL 幂等跳过上游请求。

## 2026-09-14 VPS 验收

- 单次正式任务对当前六个 Swap 均写入 `PASS` capture，失败数为 0。
- `US100S`、`US500S`、`XAUS`、`XAGS` 解析为 `rates`；`USOILP`、`UKOILP` 解析为 `points`。
- 正式模拟只处理开仓后的 applied event；本次历史 applied 早于实验开仓，因此未回填融资成本。
- `2026-09-14T21:05:00Z` 事件变为 `latest_applied` 后，VPS 本地新增 8 条成本事件：UKOILP 两腿按 points；US100S、US500S、XAUS 各两腿按 ACT/360 rates。
- rate 类使用 `2026-09-14T21:02:08Z` 真实整包 mark 观察；当合约级 source time 缺失时，明确以 retrieved time 为证据时间，并保存 observation id。
- XAGS 在该 applied event 之后才开仓，因此没有补记当日融资；USOILP 尚未通过 1M L2 流动性闸门，也没有融资事件。
- 紧接着重复执行一次任务，新增融资事件为 0，验证来源身份和事件 id 的幂等保护有效。

## 2026-09-15 六标的方向复核与修正

- 官方页面逐一核对结果：UKOILP 与 USOILP 为 Long Receive / Short Pay；US100S、US500S、XAUS、XAGS 为 Long Pay / Short Receive。
- UKOILP、USOILP 使用 `basis=points`，确认页面方向与 API 点数符号一致：正点数是持仓方收取现金流，负点数是持仓方支付现金流。
- US100S、US500S、XAUS、XAGS 使用 `basis=rates`，原 `positive_is_cashflow` 逻辑与官方页面一致，无需修正。
- 生产中已有的 UKOILP 错误事件不修改、不删除；迁移追加 V2 替代事件，并由 `supersedes_event_id` 保留完整修正血缘。USOILP 尚未开仓，没有需修正的历史事件，但未来按 V2 公式计算。
