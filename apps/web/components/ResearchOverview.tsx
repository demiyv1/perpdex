"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import { useCallback, useRef, useState } from "react";
import { useLanguage } from "./Language";
import { ComponentSkeleton, MetricCard, Panel, StatusBadge } from "./UI";
import { ProtocolTreasuryIncomeChart, type ProtocolVaultPoint } from "./ProtocolVaultChart";
import { PlatformMetricCharts, type PlatformMetricPoint } from "./PlatformMetricCharts";
import { cachedApiFetch } from "@/lib/api-cache";
import { useVisiblePolling } from "./useVisiblePolling";
import { dataFreshness, utcTimestamp } from "@/lib/data-freshness";

type Market = {
  symbol: string;
  gross_open_interest: string | null;
  trading_status: string;
};

type Experiment = {
  id: string;
  asset: string;
  status: string;
  phase?: string;
  sample_size: number;
  conclusion_allowed: boolean;
  comparison_allowed?: boolean;
};

type ApiMeta = {
  as_of: string | null;
  retrieved_at?: string | null;
  validation_status: string;
  data_mode: string;
  sample_size: number;
  notice: string;
  na_reason?: string | null;
  source_timestamp?: string | null;
  freshness_status?: string;
  last_updated_at?: string | null;
};

export type MarketPayload = { data: { items: Market[] }; meta: ApiMeta };
export type ExperimentPayload = { data: { items: Experiment[] }; meta: ApiMeta };
export type ListingPayload = {
  data: { items: unknown[] };
  meta: ApiMeta & {
    current_market_count?: number;
    historical_market_count?: number;
    tracked_market_count?: number;
    event_counts?: Record<string, number>;
  };
};

type PlatformStats = {
  user_open_interest_usd: string | null;
  user_open_interest_basis: string;
  excludes_olp_counterparty: boolean;
  reported_total_open_interest_usd: string | null;
  olp_counterparty_open_interest_usd: string | null;
  total_volume_24h_usd: string | null;
  protocol_tvl_usd: string | null;
  protocol_tvl_scope: string;
  olp_capacity_usd: string | null;
  olp_capacity_status: string;
  olp_capacity_na_reason: string | null;
  olp_vault_balance_usdc: string | null;
  olp_vault_balance_label: string;
  olp_vault_balance_scope: string;
  olp_vault_chain: string;
  olp_vault_address: string;
  olp_usdc_contract: string;
  olp_vault_block_number: number | null;
  olp_vault_retrieved_at: string | null;
  olp_vault_source: string;
  olp_vault_data_status: string;
  olp_vault_na_reason: string | null;
};

type DataHealth = {
  overall: string;
  open_alerts?: string[];
  swap_schedule?: { parser_status?: string };
  long_hold_experiment?: { overall?: string };
};

export type PlatformStatsPayload = { data: PlatformStats; meta: ApiMeta };
export type DataHealthPayload = { data: DataHealth; meta: ApiMeta };
export type ProtocolVaultPayload = {
  data: {
    latest: ProtocolVaultPoint | null;
    series: ProtocolVaultPoint[];
    wallet_address: string;
    update_schedule: string;
  };
  meta: ApiMeta;
};
export type PlatformHistoryPayload = {
  data: { series: PlatformMetricPoint[]; window_days: number; update_schedule: string };
  meta: ApiMeta;
};
export type OlpOverviewPayload = {
  data: {
    onchain_verified_tvl: string | null;
    tvl_difference_pct: string | null;
    total_pools: number;
    publication_status: string;
  };
  meta: ApiMeta;
};

export type ResearchSnapshot = {
  markets: Market[] | null;
  experiments: Experiment[] | null;
  marketMeta: ApiMeta | null;
  experimentMeta: ApiMeta | null;
  listingMeta: ApiMeta | null;
  platformStats: PlatformStats | null;
  platformMeta: ApiMeta | null;
  dataHealth: DataHealth | null;
  healthMeta: ApiMeta | null;
  currentMarkets: number | null;
  historicalMarkets: number | null;
  newListings: number | null;
  protocolVault: ProtocolVaultPayload["data"] | null;
  protocolVaultMeta: ApiMeta | null;
  platformHistory: PlatformHistoryPayload["data"] | null;
  platformHistoryMeta: ApiMeta | null;
  olpOverview: OlpOverviewPayload["data"] | null;
  olpOverviewMeta: ApiMeta | null;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

function compactUsd(value: string | number | null | undefined) {
  if (value === null || value === undefined) return "N/A";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "N/A";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(numeric);
}

function compactUsdc(value: string | number | null | undefined) {
  if (value === null || value === undefined) return "N/A";
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "N/A";
  return `${new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 2,
  }).format(numeric)} USDC`;
}

function utc(value: string | null | undefined) {
  if (!value) return "N/A";
  const date = new Date(value);
  return Number.isNaN(date.valueOf()) ? "N/A" : `${date.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

function fulfilled<T>(result: PromiseSettledResult<T>): T | null {
  return result.status === "fulfilled" ? result.value : null;
}

function hasResearchData(snapshot: ResearchSnapshot | null): boolean {
  return Boolean(snapshot && [
    snapshot.markets,
    snapshot.experiments,
    snapshot.platformStats,
    snapshot.dataHealth,
    snapshot.protocolVault,
    snapshot.platformHistory,
    snapshot.olpOverview,
  ].some(value => value !== null));
}

export function ResearchOverview({
  showModules = true,
  initialSnapshot = null,
  initialError = null,
}: {
  showModules?: boolean;
  initialSnapshot?: ResearchSnapshot | null;
  initialError?: string | null;
} = {}) {
  const { pick } = useLanguage();
  const [snapshot, setSnapshot] = useState<ResearchSnapshot | null>(initialSnapshot);
  const [loading, setLoading] = useState(!hasResearchData(initialSnapshot));
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const hasSnapshot = useRef(hasResearchData(initialSnapshot));

  const load = useCallback(async (background = false) => {
    if (background) setRefreshing(true);
    else setLoading(true);
    const read = async <T,>(path: string): Promise<T> => {
      const response = await cachedApiFetch(`${API_BASE}${path}`, {}, { preferCache: !background });
      if (!response.ok) throw new Error(`API_${response.status}`);
      return response.json() as Promise<T>;
    };
    try {
      const results = await Promise.allSettled([
        read<MarketPayload>("/api/v1/markets?platform=Variational&instrument_type=SWAP&limit=100"),
        read<ExperimentPayload>("/api/v1/experiments/long-hold?limit=50"),
        read<ListingPayload>("/api/v1/listings?platform=Variational&view=markets&limit=5"),
        read<PlatformStatsPayload>("/api/v1/platform-stats"),
        read<DataHealthPayload>("/api/v1/data-health"),
        read<ProtocolVaultPayload>("/api/v1/protocol-vault?days=30"),
        read<PlatformHistoryPayload>("/api/v1/platform-stats/history?days=30"),
        read<OlpOverviewPayload>("/api/v1/olp/overview"),
      ] as const);
      const markets = fulfilled(results[0]);
      const experiments = fulfilled(results[1]);
      const listings = fulfilled(results[2]);
      const platform = fulfilled(results[3]);
      const health = fulfilled(results[4]);
      const protocolVault = fulfilled(results[5]);
      const platformHistory = fulfilled(results[6]);
      const olpOverview = fulfilled(results[7]);
      const successCount = results.filter(result => result.status === "fulfilled").length;
      if (successCount > 0) {
        setSnapshot(previous => ({
          markets: markets?.data.items ?? previous?.markets ?? null,
          experiments: experiments?.data.items ?? previous?.experiments ?? null,
          marketMeta: markets?.meta ?? previous?.marketMeta ?? null,
          experimentMeta: experiments?.meta ?? previous?.experimentMeta ?? null,
          listingMeta: listings?.meta ?? previous?.listingMeta ?? null,
          platformStats: platform?.data ?? previous?.platformStats ?? null,
          platformMeta: platform?.meta ?? previous?.platformMeta ?? null,
          dataHealth: health?.data ?? previous?.dataHealth ?? null,
          healthMeta: health?.meta ?? previous?.healthMeta ?? null,
          currentMarkets: listings ? listings.meta.current_market_count ?? listings.meta.tracked_market_count ?? 0 : previous?.currentMarkets ?? null,
          historicalMarkets: listings ? listings.meta.historical_market_count ?? listings.meta.tracked_market_count ?? 0 : previous?.historicalMarkets ?? null,
          newListings: listings ? listings.meta.event_counts?.FIRST_SEEN_BY_CARRYSCOPE ?? 0 : previous?.newListings ?? null,
          protocolVault: protocolVault?.data ?? previous?.protocolVault ?? null,
          protocolVaultMeta: protocolVault?.meta ?? previous?.protocolVaultMeta ?? null,
          platformHistory: platformHistory?.data ?? previous?.platformHistory ?? null,
          platformHistoryMeta: platformHistory?.meta ?? previous?.platformHistoryMeta ?? null,
          olpOverview: olpOverview?.data ?? previous?.olpOverview ?? null,
          olpOverviewMeta: olpOverview?.meta ?? previous?.olpOverviewMeta ?? null,
        }));
        hasSnapshot.current = true;
      }
      setError(successCount === results.length
        ? null
        : successCount > 0 || hasSnapshot.current
          ? "PARTIAL_REFRESH_FAILED_SHOWING_LAST_SUCCESS"
          : "LIVE_OVERVIEW_UNAVAILABLE");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useVisiblePolling(() => load(hasSnapshot.current), hasResearchData(initialSnapshot));

  const markets = snapshot?.markets ?? [];
  const experiments = snapshot?.experiments ?? [];
  const activeExperiments = experiments.filter((item) => item.status === "ACTIVE");
  // Every validated long-hold study is atomically opened with four fixed legs:
  // Variational Long/Short and TradeXYZ Long/Short. sample_size is the number
  // of overlapping complete study days, so it must not be used as a leg count.
  const activeLegs = activeExperiments.length * 4;
  const eligibleConclusions = experiments.filter((item) => item.conclusion_allowed).length;
  const comparable = experiments.filter((item) => item.comparison_allowed).length;
  const openMarkets = markets.filter((item) => item.trading_status === "OPEN").length;
  const asOf = snapshot?.marketMeta?.as_of ?? snapshot?.marketMeta?.retrieved_at;
  const platformFreshness = dataFreshness(snapshot?.platformMeta, 5 * 60_000);
  const platformLiveMeta = `${platformFreshness.status} · last_updated_at ${utcTimestamp(platformFreshness.lastUpdatedAt)} · n=${snapshot?.platformMeta?.sample_size ?? 0} · ${snapshot?.platformMeta?.validation_status ?? "PENDING"}`;
  const alertCount = snapshot?.dataHealth?.open_alerts?.length ?? 0;
  const settlementPoolCount = snapshot?.olpOverview?.total_pools;
  const settlementPoolLabel = settlementPoolCount === undefined || settlementPoolCount === null
    ? "N/A"
    : String(settlementPoolCount);

  const modules = [
    {
      href: "/dex/variational/markets?view=assets",
      code: "MK",
      title: pick("市场观测", "Market Observatory"),
      value: snapshot?.currentMarkets != null ? pick(`${snapshot.currentMarkets} 个市场`, `${snapshot.currentMarkets} markets`) : "…",
      detail: pick(`${markets.length} 个 Swap · ${openMarkets} 个标准开市`, `${markets.length} swaps · ${openMarkets} in standard open status`),
      status: snapshot?.marketMeta?.validation_status ?? "PENDING",
      tone: "good" as const,
    },
    {
      href: "/experiments/long-hold",
      code: "LH",
      title: pick("长期成本对照", "Long-hold Cost Study"),
      value: snapshot?.experiments ? pick(`${activeExperiments.length} 个运行中`, `${activeExperiments.length} active`) : "…",
      detail: pick(`${activeLegs} 条模拟腿 · 30D 结论 ${eligibleConclusions}/${experiments.length}`, `${activeLegs} simulated legs · 30D conclusions ${eligibleConclusions}/${experiments.length}`),
      status: snapshot?.experimentMeta?.validation_status ?? "PENDING",
      tone: "good" as const,
    },
    {
      href: "/dex/variational/listings",
      code: "LS",
      title: pick("上市追踪", "Listing Tracker"),
      value: snapshot?.newListings != null ? pick(`${snapshot.newListings} 个新增`, `${snapshot.newListings} new`) : "…",
      detail: pick(`当前在架 ${snapshot?.currentMarkets ?? 0} · 历史发现 ${snapshot?.historicalMarkets ?? 0}`, `Current ${snapshot?.currentMarkets ?? 0} · historical ${snapshot?.historicalMarkets ?? 0}`),
      status: snapshot?.listingMeta?.validation_status ?? "PENDING",
      tone: "info" as const,
    },
    {
      href: "/dex/variational/onchain",
      code: "OC",
      title: pick("链上核验", "On-chain Verification"),
      value: compactUsd(snapshot?.olpOverview?.onchain_verified_tvl),
      detail: snapshot?.olpOverview ? pick(`${settlementPoolLabel} 个 Settlement Pools · TVL 差异 ${snapshot.olpOverview.tvl_difference_pct ?? "N/A"}%`, `${settlementPoolLabel} Settlement Pools · TVL difference ${snapshot.olpOverview.tvl_difference_pct ?? "N/A"}%`) : pick("等待链上快照", "Awaiting on-chain snapshot"),
      status: snapshot?.olpOverview?.publication_status ?? "PENDING",
      tone: snapshot?.olpOverview?.publication_status === "READY_FOR_TEST_PUBLICATION" ? "good" as const : "warning" as const,
    },
    {
      href: "/dex/variational/data-health",
      code: "DH",
      title: pick("数据健康", "Data Health"),
      value: snapshot?.dataHealth?.overall ?? "…",
      detail: pick(`${alertCount} 个开放告警 · Schema ${snapshot?.dataHealth?.swap_schedule?.parser_status ?? "N/A"}`, `${alertCount} open alerts · schema ${snapshot?.dataHealth?.swap_schedule?.parser_status ?? "N/A"}`),
      status: snapshot?.dataHealth?.overall ?? "PENDING",
      tone: alertCount > 0 ? "warning" as const : "good" as const,
    },
    {
      href: "/methodology",
      code: "MD",
      title: pick("研究方法", "Methodology"),
      value: pick("证据优先", "Evidence first"),
      detail: pick("费率 · OI · 成本符号 · 证据血缘", "Rates · OI · cost signs · evidence lineage"),
      status: "CURRENT",
      tone: "info" as const,
    },
  ];

  return <>
    {error && <div className="market-alert critical overview-alert"><strong>{error}</strong><span>{pick("保留最后一次成功总览；错误不会显示为零。", "The last successful overview is retained; errors are never rendered as zero.")}</span></div>}
      <div className="metric-grid platform-metrics">
        <MetricCard loading={!snapshot?.platformStats} source={pick("官方 API", "Official API")} label={pick("用户未平仓名义金额（OI）", "User open notional (OI)")} definition={pick("把所有市场的用户多头 OI 与空头 OI 相加；不是独立用户数，也不含 OLP 对手方的镜像仓位。", "Sum of reported user long and short open interest across markets. It is not a user count and excludes the mirrored OLP counterparty side.")} value={compactUsd(snapshot?.platformStats?.user_open_interest_usd)} detail={pick("逐市场 Long + Short · 不含 OLP 对手方 / 对冲一侧", "Sum of market Long + Short · excludes the OLP counterparty side")} tone="info" sample={`n=${snapshot?.platformMeta?.sample_size ?? 0}`} validation={snapshot?.platformMeta?.validation_status} meta={platformLiveMeta} />
        <MetricCard loading={!snapshot?.platformStats} source={pick("官方 API", "Official API")} label={pick("24H 成交额", "24H Volume")} value={compactUsd(snapshot?.platformStats?.total_volume_24h_usd)} detail={pick("Variational 平台过去 24 小时", "Variational platform, trailing 24 hours")} tone="good" sample={`n=${snapshot?.platformMeta?.sample_size ?? 0}`} validation={snapshot?.platformMeta?.validation_status} meta={platformLiveMeta} />
        <MetricCard loading={!snapshot?.platformStats} source={pick("官方 API", "Official API")} label={pick("官方结算池 TVL", "Official Settlement Pool TVL")} definition={pick("Variational /metadata/stats 的 tvl 字段，与链上全部 Settlement Pools 的 USDC 余额合计采用同一核验口径；不包含 Core OLP 金库余额。", "The Variational /metadata/stats tvl field uses the same verification scope as the on-chain USDC balance sum across all Settlement Pools. It excludes the Core OLP Vault balance.")} value={compactUsd(snapshot?.platformStats?.protocol_tvl_usd)} detail={pick("Settlement Pools 口径 · 不含 Core OLP 金库", "Settlement Pools scope · excludes Core OLP Vault")} tone="info" sample="official TVL" validation={snapshot?.platformMeta?.validation_status} meta={platformLiveMeta} />
        <MetricCard loading={!snapshot?.platformStats} source={pick("链上核验", "On-chain")} label={pick("Arbitrum OLP 金库余额", "Arbitrum OLP Vault Balance")} definition={pick("指定 Core OLP 地址当时持有的原生 USDC；不包含已经转入结算池或外部对冲场所的资金。", "Native USDC held by the designated Core OLP address at the snapshot time. It excludes capital already deployed to Settlement Pools or external hedging venues.")} value={compactUsdc(snapshot?.platformStats?.olp_vault_balance_usdc)} detail={pick("不包含正在对冲部分 · 指定地址原生 USDC balanceOf", "Excludes capital currently hedging · native USDC balanceOf for the specified wallet")} tone={snapshot?.platformStats?.olp_vault_data_status === "FRESH" ? "good" : "warning"} sample="0x74bb…f2cd" validation={snapshot?.platformStats?.olp_vault_data_status ?? "UNAVAILABLE"} meta={snapshot?.platformStats?.olp_vault_block_number ? `ARBITRUM · block ${snapshot.platformStats.olp_vault_block_number} · ${utc(snapshot.platformStats.olp_vault_retrieved_at)}` : snapshot?.platformStats?.olp_vault_na_reason ?? "ARBITRUM_RPC_UNAVAILABLE"} />
        <MetricCard loading={!snapshot?.protocolVault} source={pick("链上核验", "On-chain")} label={pick("协议金库余额", "Protocol Vault Balance")} value={compactUsdc(snapshot?.protocolVault?.latest?.balance_usdc)} detail={pick("指定地址 Arbitrum 原生 USDC 余额 · 每日 00:00 UTC 固化", "Native USDC balance of the specified Arbitrum wallet · captured daily at 00:00 UTC")} tone={snapshot?.protocolVault?.latest ? "good" : "warning"} sample="0x5e91…d645" validation={snapshot?.protocolVaultMeta?.validation_status ?? "NOT_TESTED"} meta={snapshot?.protocolVault?.latest ? `ARBITRUM · block ${snapshot.protocolVault.latest.source_block_number} · ${utc(snapshot.protocolVault.latest.retrieved_at)}` : snapshot?.protocolVaultMeta?.na_reason ?? "NO_DAILY_SNAPSHOT"} />
      </div>

      <div className="platform-metric-note"><span>DATA SCOPE</span><p>{pick("用户 OI = 全部市场的用户 Long OI + Short OI，不计入 OLP 对手方镜像名义 OI。官方结算池 TVL 与链上结算池 TVL 均采用 Settlement Pools 口径，不包含 Core OLP 金库；OLP 金库卡仅表示指定 Arbitrum 地址持有的原生 USDC 链上余额，也不等同于完整 OLP Capacity。", "User OI is the sum of user Long OI and Short OI across all markets and excludes mirrored OLP counterparty notional. Official and on-chain Settlement Pool TVL use the same scope and exclude the Core OLP Vault. The OLP vault card is only the native USDC held by the specified Arbitrum wallet and is not total OLP capacity.")}</p></div>

      <Panel title={pick("平台指标 · 30 日观测", "Platform metrics · 30-day observation")} sub={pick("每日 00:00 UTC 固化 · 缺失日不补零", "Captured daily at 00:00 UTC · missing days are not zero-filled")} className="platform-history-panel">
        {snapshot?.platformHistory?.series.length ? <>
          <PlatformMetricCharts points={snapshot.platformHistory.series} />
          <p className="protocol-vault-disclaimer">{pick(`最近 ${snapshot.platformHistory.series.length}/30 个有效 UTC 日点。用户 OI 不含 OLP 对手方；成交额为各日快照时刻官方 trailing 24H 值。`, `${snapshot.platformHistory.series.length}/30 valid UTC-day points. User OI excludes the OLP counterparty; volume is the official trailing-24H value at each snapshot.`)}</p>
        </> : loading ? <ComponentSkeleton label={pick("正在读取平台历史快照", "Loading platform history snapshot")} rows={4} /> : <div className="empty-state"><strong>{pick("等待首个 UTC 日快照", "Waiting for the first UTC daily snapshot")}</strong><p>NO_DAILY_PLATFORM_SNAPSHOT</p></div>}
      </Panel>

      <Panel title={pick("协议金库正向余额增量（实验参考）", "Positive treasury balance change (experimental)")} sub={pick("每日正向 USDC 余额变化 · UTC 0 点日界 · 非经审计收入", "Positive daily USDC balance change · UTC day boundary · not audited revenue")} className="protocol-vault-panel">
        {snapshot?.protocolVault?.series.length ? <>
          <ProtocolTreasuryIncomeChart points={snapshot.protocolVault.series} />
          <p className="protocol-vault-disclaimer">{pick("实验口径：正向余额增量 = max(当日金库余额 − 前一日金库余额, 0)。充值、调拨等同样会增加余额，因此该指标不是经审计的会计收入。", "Experimental basis: positive balance change = max(current treasury balance − prior-day balance, 0). Deposits and transfers can also increase the balance, so this is not audited accounting revenue.")}</p>
        </> : loading ? <ComponentSkeleton label={pick("正在读取协议金库快照", "Loading protocol vault snapshot")} rows={4} /> : <div className="empty-state"><strong>{pick("等待首个 UTC 日快照", "Waiting for the first UTC daily snapshot")}</strong><p>NO_DAILY_SNAPSHOT</p></div>}
      </Panel>

      {showModules && <section className="module-preview-section">
        <header><div><span>{pick("已上线研究板块", "Live research modules")}</span><h2>{pick("从总览直达每一条证据链", "Open every evidence trail from the overview")}</h2></div><small>{pick("数据预览 · 点击进入完整板块", "Live preview · open the full module")}</small></header>
        <div className="module-preview-grid">
          {modules.map((module) => <Link href={module.href} className="module-preview-card" key={module.href}>
            <div className="module-preview-top"><span className="module-code">{module.code}</span><StatusBadge tone={module.tone}>{module.status}</StatusBadge></div>
            <div><h3>{module.title}</h3><strong>{module.value}</strong><p>{module.detail}</p></div>
            <span className="module-open">{pick("打开板块", "Open module")} <b>↗</b></span>
          </Link>)}
        </div>
      </section>}

      {showModules && <div className="dashboard-grid overview-live-grid">
        <Panel title={pick("研究结论闸门", "Research conclusion gates")} sub={pick("不以短样本生成平台胜负", "No venue winner from a short sample")} className="span-3">
          <div className="gate-stack overview-gates">
            <div><span>{pick("运行中实验", "Active studies")}</span><StatusBadge tone="good">{activeExperiments.length} ACTIVE</StatusBadge></div>
            <div><span>{pick("30D 初步结论", "30D preliminary")}</span><StatusBadge tone={eligibleConclusions > 0 ? "good" : "warning"}>{eligibleConclusions} / {experiments.length}</StatusBadge></div>
            <div><span>{pick("90D 平台比较", "90D comparison")}</span><StatusBadge tone={comparable > 0 ? "good" : "warning"}>{comparable} / {experiments.length}</StatusBadge></div>
            <div><span>{pick("新增上市事件", "New listing events")}</span><StatusBadge tone="info">{snapshot?.newListings ?? 0}</StatusBadge></div>
          </div>
          <p className="overview-gate-note">{pick("当前可以查看原始费率、成本与现金流，但只有满足完整日期和覆盖率门槛后才输出“更线性 / 更稳定”的比较结论。", "Raw rates, costs and cashflows are visible now. ‘More linear / more stable’ comparisons remain locked until complete-day and coverage gates pass.")}</p>
        </Panel>
      </div>}
      <p className="overview-refresh-state">{refreshing ? pick("正在后台刷新；现有快照保持显示", "Refreshing in the background; the current snapshot remains visible") : `${platformFreshness.status} · last_updated_at ${utcTimestamp(platformFreshness.lastUpdatedAt)} · ${pick("市场状态时间", "market status time")} ${utc(asOf)}`}</p>
  </>;
}
