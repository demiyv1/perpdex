export type Tone = "good" | "warning" | "critical" | "muted" | "info";

export const meta = {
  asOf: "2026-09-12 00:15 UTC",
  version: "fixture-v1",
  mode: "FIXTURE",
  sampleSize: 0,
};

export const summary = [
  { label: "Swap 数量", value: "3", detail: "冻结匿名资产", sample: "n=3", tone: "info" as Tone },
  { label: "Gross OI", value: "$11.4M", detail: "VAR fixture 合计", sample: "n=3", tone: "info" as Tone },
  { label: "用户净敞口", value: "$270K", detail: "Long OI − Short OI", sample: "n=3", tone: "warning" as Tone },
  { label: "自然净额", value: "94.40%", detail: "演示计算", sample: "n=3", tone: "good" as Tone },
  { label: "已验证映射", value: "1 / 3", detail: "其余禁止比较", sample: "n=3", tone: "warning" as Tone },
];

export const trend = [91, 92.5, 91.9, 94.4, 93.6, 96.2, 95.1];

export const assets = [
  { id: "asset-brent", asset: "BRENTOIL", name: "Brent Crude Oil", assetClass: "Commodity", venues: "VAR · XYZ", mark: "$100.16", grossOi: "$4.70M", netting: "97.45%", mapping: "PROBABLE_MATCH", freshness: "NOT_TESTED" },
  { id: "asset-gold", asset: "GOLD", name: "Gold", assetClass: "Commodity", venues: "VAR · XYZ", mark: "$2,518.40", grossOi: "$3.31M", netting: "96.07%", mapping: "NEEDS_REVIEW", freshness: "NOT_TESTED" },
  { id: "asset-nvda", asset: "NVDA", name: "NVIDIA", assetClass: "Equity", venues: "VAR · XYZ", mark: "$178.60", grossOi: "$3.39M", netting: "89.68%", mapping: "AUTO_VERIFIED", freshness: "NOT_TESTED" },
];

export const listings = [
  { asset: "BRENTOIL", event: "DISCOVERED", detected: "09-10 15:05", tradable: "09-10 15:12", mapping: "PROBABLE_MATCH", status: "NOT_TESTED" },
  { asset: "NVDA", event: "SCHEMA_CHANGE", detected: "09-11 08:05", tradable: "N/A · schema 暂停", mapping: "AUTO_VERIFIED", status: "PAUSED" },
  { asset: "GOLD", event: "DELISTED", detected: "09-11 19:05", tradable: "N/A · 已下架", mapping: "NEEDS_REVIEW", status: "NOT_TESTED" },
];

export const cohorts = Array.from({ length: 8 }, (_, index) => ({
  id: `rolling-${index}`,
  asset: ["BRENTOIL", "GOLD", "NVDA"][index % 3],
  type: "ROLLING_30D",
  start: `09-${String(index + 1).padStart(2, "0")} 00:05`,
  elapsed: `${index + 1} / 30D`,
  status: index < 5 ? "ACTIVE" : "INCOMPLETE",
  eligibility: "INELIGIBLE",
  confidence: "UNVERIFIED",
  reason: "FIXTURE_DATA · FUNDING_SCHEMA_UNVERIFIED",
}));

export const health = [
  { component: "Fixture contract", status: "PASS", reason: "45 项本地测试通过；不可替代 live 验证", last: "09-12" },
  { component: "Variational public metadata", status: "PASS", reason: "官方只读 API schema 已验证；Swap 分类仍为 PARTIAL", last: "09-12" },
  { component: "TradeXYZ live", status: "NOT_TESTED", reason: "DEX 尚未动态确认", last: "—" },
  { component: "Funding direction", status: "PAUSED", reason: "SINGLE_RATE_AMBIGUOUS", last: "—" },
  { component: "Backup restore", status: "NOT_TESTED", reason: "未连接 VPS 与对象存储", last: "—" },
];

export const methodology = [
  {
    title: "上市发现口径",
    body: "本站的上市发现从生产监测起点向前记录。“当前在架市场”只统计最新状态为 OBSERVED 的市场；“历史发现总数”是不可回退的唯一市场累计数，所以下架资产会从当前数剔除，但其发现、下架和重新出现事件不会从账本删除。BASELINE_OBSERVED 表示监测启动时已经存在；“首次发现”表示此后首次出现在完整市场集合中。两者都不是交易所官方公告时间。FIRST_VALID_TRADABLE 只在 mark 与不超过 600 秒的公开双边报价同时存在时记录。连续三个完整 discovery 快照缺失后才记录 NO_LONGER_OBSERVED，避免把单次采集失败误报为下架。",
    formula: "current_markets = count(status = OBSERVED); historical_discovered ≥ current_markets",
    tags: ["PROSPECTIVE ONLY", "3-SNAPSHOT CONFIRMATION", "RAW EVIDENCE"],
  },
  {
    title: "Arbitrum OLP 金库余额口径",
    body: "本站在同一 Arbitrum 区块对原生 USDC 合约调用 decimals() 与 balanceOf(0x74bb…f2cd)，并以 6 位精度转换为 USDC。该值仅表示指定地址当前持有的链上 USDC，注明为“Arbitrum OLP金库余额（不包含正在对冲部分）”；它不包含已经用于对冲、转移到其他地址或链外的资产，也不等同于完整 OLP Capacity。RPC 结果缓存 60 秒，失败时最多保留 900 秒陈旧值并明确标记 STALE。",
    formula: "vault_balance_usdc = USDC.balanceOf(OLP_wallet) ÷ 10⁶",
    tags: ["ARBITRUM", "ONCHAIN BALANCEOF", "60S CACHE", "NOT TOTAL CAPACITY"],
    sources: [
      { label: "Arbiscan · OLP Wallet", href: "https://arbiscan.io/address/0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd" },
      { label: "Arbiscan · Native USDC", href: "https://arbiscan.io/token/0xaf88d065e77c8cc2239327c5edb3a432268e5831" },
    ],
  },
  {
    title: "Core OLP 外部资金流口径",
    body: "“外部流入”仅统计非 Settlement Pool 地址转入已配置官方 Core OLP 地址的 Arbitrum 原生 USDC；“外部流出”为相反方向；“外部净注资”是在同一滚动 24 小时窗口内用流入减去流出。三者与 OLPToPoolTransfer 注资事件、Pool → Core OLP 回流及 Pool 净部署分开计算。对手方可能属于团队、用户或运营方，但仅凭转账无法确认身份和用途，因此外部净注资不等于利润、经审计收入或已确认用户净充值。两个方向的索引未完整覆盖窗口时统一显示 N/A。",
    formula: "external_net_contribution_24h = non_pool_inflow_to_core_olp - core_olp_outflow_to_non_pool",
    tags: ["ARBITRUM NATIVE USDC", "NON-POOL COUNTERPARTIES", "ROLLING 24H", "DERIVED", "FAIL CLOSED"],
    sources: [
      { label: "Arbiscan · Core OLP", href: "https://arbiscan.io/address/0x74bbbb0e7f0bad6938509dd4b556a39a4db1f2cd" },
      { label: "Arbiscan · Native USDC", href: "https://arbiscan.io/token/0xaf88d065e77c8cc2239327c5edb3a432268e5831" },
    ],
  },
  {
    title: "协议金库正向余额增量口径",
    body: "本站在每日 UTC 0 点日界后读取 0x5e91…d645 的 Arbitrum 原生 USDC 余额，并写入 PostgreSQL 日快照。“协议金库正向余额增量（实验参考）”按 max(当日余额 − 前一日余额, 0) 计算；充值、运营拨款和其他调拨同样可能形成正向余额变化，因此不是经审计的会计收入。价值捕获页面展示 90 日，相关日快照保留 92 日循环窗口。",
    formula: "experimental_treasury_income = max(balance_today - balance_previous_day, 0)",
    tags: ["UTC DAY BOUNDARY", "92D ROLLING RETENTION", "EXPERIMENTAL", "NOT AUDITED REVENUE"],
    sources: [
      { label: "Arbiscan · Protocol Wallet", href: "https://arbiscan.io/address/0x5e91b40467fb8902c46a7b6cb90482363188d645" },
      { label: "Arbiscan · Native USDC", href: "https://arbiscan.io/token/0xaf88d065e77c8cc2239327c5edb3a432268e5831" },
    ],
  },
  {
    title: "Variational 价值捕获口径",
    body: "Variational 最新公开说法是：TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR，详细执行规则将在 TGE 前公布。本站使用与平台总览“协议金库正向余额增量（实验参考）”完全相同的 UTC 日快照。余额增量可能来自充值、调拨或其他资金流，因此不等于经审计收入或已执行回购。7D/30D 年化参考额只在对应连续窗口完整时计算；每 1B 成交额余额增量使用同日 Perp 与 Swap 成交额之和作为分母；页面只展示最近 90 日。",
    formula: "experimental_reference = max(daily_treasury_balance_change, 0) × 100%",
    tags: ["EXPERIMENTAL", "SAME DAILY VAULT SNAPSHOT", "NOT REVENUE", "NOT EXECUTED BUYBACK"],
    sources: [
      { label: "Variational · Building a generational decentralized trading platform", href: "https://x.com/i/article/2102929439063765192" },
    ],
  },
  {
    title: "现金流与成本符号",
    body: "signed_cashflow_usd > 0 表示模拟账户收取，< 0 表示支付；有效融资事件的 cost_usd 使用相反符号。历史旧口径开仓事件中的负 cost_usd 只作为“历史有符号价格偏离”保留在审计明细和 CSV，不解释为开仓返佣或用户实际收益，也不进入当前可比较执行成本与总成本汇总。",
    formula: "cost_usd = −signed_cashflow_usd",
    tags: ["＋ COST = PAY", "− COST = RECEIVE"],
  },
  {
    title: "Swap 与 Perp 费率分离",
    body: "Variational Swap 分别发布 Long 与 Short 融资值，两侧通常不对称，且任一方向都可能支付或收取。普通 Perp 的“正 funding rate 表示 Long 支付”只适用于 Perp，不能用来解释 Swap 的方向字段。",
    tags: ["EXPLICIT_BILATERAL", "NO SIDE INVERSION"],
    sources: [
      { label: "Variational · Swaps", href: "https://docs.variational.io/omni/trading/swaps" },
      { label: "Variational · Perp Funding", href: "https://docs.variational.io/omni/trading/funding-rates" },
    ],
  },
  {
    title: "Rates 结算公式",
    body: "指数和金属 Swap 当前使用 basis=rates。API 的有符号 Long/Short 年率直接表示该持仓方现金流方向，不再因 Short 方向进行二次反转；日融资采用 ACT/360。",
    formula: "cashflow_usd = position_notional_usd × signed_annual_rate ÷ 360",
    tags: ["SIGNED_ANNUAL_DECIMAL", "ACT/360"],
  },
  {
    title: "双边融资报价分解（推导）",
    body: "净融资现金流与隐含报价成本是两个不同指标。本站使用公开 Long/Short 双边源值推导中间 carry 与每侧半价差：Short 即使最终净收取，也可能因为收取金额低于双边中间值而承担正的隐含价差成本。该结果只作数学分解，不宣称为官方 SOFR、平台手续费或经纪商收入。",
    formula: "long_cost = −long_cashflow; short_cost = −short_cashflow; midpoint_carry = (long_cost − short_cost) ÷ 2; half_spread = (long_cost + short_cost) ÷ 2",
    tags: ["DERIVED_NOT_OFFICIAL_FEE", "BILATERAL MIDPOINT", "NO LEDGER REWRITE"],
    sources: [{ label: "Variational · Swap Funding", href: "https://docs.variational.io/omni/trading/swaps#swaps-funding" }],
  },
  {
    title: "Points 结算公式",
    body: "原油 Swap 当前使用 basis=points。正 points 表示该持仓方收取，负 points 表示支付；金额只依赖固定持仓数量和方向 points。close price 与 notional 仅作为审计上下文，不参与该金额公式。",
    formula: "cashflow_usd = fixed_position_quantity × signed_directional_points",
    tags: ["PRICE_POINTS", "variational-points-cashflow-v2"],
  },
  {
    title: "Applied 事件边界",
    body: "Swap 融资每日在市场收盘应用。实验只入账开仓之后、具有唯一来源身份的 latest_applied 事件；开仓前事件不补录，缺失区间不记为零，周末或节假日倍数只采用来源已经给出的值。",
    tags: ["17:00 ET", "NO HISTORICAL BACKFILL", "FAIL CLOSED"],
    sources: [{ label: "Variational · Swap Funding", href: "https://docs.variational.io/omni/trading/swaps" }],
  },
  {
    title: "不可变账本与修正",
    body: "融资、滑点和手续费保存在 append-only 事件账本中。发现公式或语义错误时不修改旧行，而是创建新版本事件并指向被替代事件。公开账本投影只读取 is_effective=true 的当前事件；可比较成本汇总还要求方法状态有效。旧口径事件仍可用于不可变审计与原有模拟账本复核，但不会被缺失值补零后混入当前执行成本比较。CSV 保留全部历史。",
    formula: "replacement.supersedes_event_id → original.event_id",
    tags: ["APPEND ONLY", "SUPERSESSION AWARE", "AUDITABLE"],
  },
  {
    title: "Funding 闸门",
    body: "缺少独立 Long/Short 方向证据时只展示原始值，不生成方向成本。单一费率默认为 SINGLE_RATE_AMBIGUOUS；schema、方向、结算时点或来源身份任一无法验证时停止入账。",
    tags: ["EXPLICIT_BILATERAL", "VERIFIED_SYMMETRIC", "SINGLE_RATE_AMBIGUOUS", "MANUAL_VERIFIED"],
  },
  {
    title: "方向执行成本（100K 与长期实验 1M）",
    body: "Variational 的 100K 模拟页与长期实验共用方向执行成本方法：同一 quotes.updated_at 下以（1K BID + 1K ASK）/ 2 为参考价，Long 使用目标规模 ASK，Short 使用目标规模 BID；单边执行成本 = 固定数量 × 方向价格偏离，BP = 单边执行成本 ÷（固定数量 × 参考价）× 10,000。100K 页面使用 100K RFQ；长期实验使用 1M RFQ 和该实验已确定的固定数量，禁止把 100K 成本乘十。TradeXYZ 使用同一 L2 订单簿的最优 BID/ASK 中点和覆盖固定数量的方向 VWAP，手续费另行计算。缺失、陈旧、交叉报价、目标报价未包围参考中点或深度不足均显示 N/A。旧 Variational 开仓因未保存同快照 1K 报价而保留原记录并标记 LEGACY_METHODOLOGY；其主卡片执行成本、BP、开仓总成本及跨平台汇总显示 N/A，原始有符号价格偏离仅在历史审计明细与 CSV 中保留。证据完整的旧 TradeXYZ 记录通过 append-only supersession 修订。",
    tags: ["100K RFQ", "1M RFQ", "DIRECTIONAL COST", "FEE SEPARATE", "LEGACY DISCLOSED"],
  },
  {
    title: "累计融资曲线",
    body: "长期成本对照主曲线只累计已验证的融资/资金费率结算，不混入开仓滑点和交易手续费。纵轴为累计成本 USD：正值表示实际支付，负值表示实际收取；执行成本在持仓卡片中独立展示。",
    tags: ["＋ PAY", "− RECEIVE", "FUNDING ONLY"],
  },
  {
    title: "CSV 审计字段",
    body: "CSV 从 PostgreSQL 权威事件账本确定性生成。supersedes_event_id 指向被替代事件，superseded_by_event_id 标识替代者，is_effective 决定该行是否仍是当前有效账本事件；methodology_status 与 metric_semantics 进一步区分当前可比较执行成本和历史有符号价格偏离。旧行及其原始成本、BP、参考价、开仓价、时间戳和计算版本不会从下载记录中删除。",
    tags: ["UTC", "DECIMAL", "is_effective"],
  },
  {
    title: "优势方向与样本门槛",
    body: "Advantage = TradeXYZ cost − Variational cost，正数表示 Variational 成本更低。统计只使用重叠且完整的日期；少于 30 个完整日不输出初步线性结论，少于 90 日或覆盖率低于 95% 不输出平台稳定性比较。",
    formula: "advantage_usd = TradeXYZ cost_usd − Variational cost_usd",
    tags: ["30D PRELIMINARY", "90D COMPARISON", "COVERAGE ≥ 95%"],
  },
  {
    title: "研究使用边界与数据纠错",
    body: "perpdex.io 仅用于独立研究与信息展示，不构成投资、交易、法律、税务或会计建议。官方来源标签只表示数据来源，不代表来源方背书本站的计算。数据可能延迟、缺失或修正；关键决策必须独立核验。数据、地址标签或口径问题可通过 Telegram @demiyv1 或 X @0xkuncai 提交公开证据进行纠错。",
    tags: ["RESEARCH ONLY", "NO ENDORSEMENT", "VERIFY INDEPENDENTLY", "CORRECTION CHANNEL"],
    sources: [{ label: "perpdex.io · 研究免责声明", href: "/disclaimer" }],
  },
];
