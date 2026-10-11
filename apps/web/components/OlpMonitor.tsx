"use client";

import Decimal from "decimal.js";
import { echarts } from "@/lib/echarts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "./Language";
import { EmptyState, MetricCard, Panel, StatusBadge } from "./UI";
import { LocalizedLink as Link } from "./LocalizedLink";
import { cachedApiFetch } from "@/lib/api-cache";
import { useVisiblePolling } from "./useVisiblePolling";
import { dataFreshness, utcTimestamp } from "@/lib/data-freshness";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

type Envelope<T> = { data: T; meta: Record<string, unknown> };
export type OlpOverview = {
  timestamp: string | null;
  publication_status: string;
  data_scope?: string;
  onchain_verified_tvl?: string | null;
  official_tvl?: string | null;
  tvl_difference?: string | null;
  tvl_difference_pct?: string | null;
  verification_match?: string | null;
  settlement_pool_tvl?: string | null;
  core_olp_vault?: string | null;
  core_olp_injection_24h?: string | null;
  unverified_source_injection_24h?: string | null;
  pool_to_core_olp_24h?: string | null;
  net_pool_deployment_24h?: string | null;
  external_capital_inflow_24h?: string | null;
  external_capital_outflow_24h?: string | null;
  external_net_contribution_24h?: string | null;
  core_olp_vault_change_24h?: string | null;
  core_olp_vault_change_7d?: string | null;
  metric_status?: Record<string, { completeness: string; na_reason: string | null }>;
  total_oi?: string | null;
  gross_implied_olp_exposure?: string | null;
  total_pools?: number;
  discovered_pool_count?: number;
  pending_pool_balance_count?: number;
  snapshot_block_number?: number | null;
  settlement_activity_day_utc?: string;
  settlement_activity_completeness?: string;
  settlement_activity_na_reason?: string | null;
  active_pool_addresses_yesterday?: number | null;
  new_pool_addresses_yesterday?: number | null;
  user_deposit_usdc_yesterday?: string | null;
  user_deposit_source_addresses_yesterday?: number | null;
  user_deposit_event_count_yesterday?: number | null;
  user_deposit_unclassified_usdc_yesterday?: string | null;
  user_deposit_unclassified_source_addresses_yesterday?: number | null;
  user_deposit_coverage?: string | null;
  user_deposit_completeness?: string | null;
  user_deposit_na_reason?: string | null;
  user_deposit_last_updated_at?: string | null;
  user_deposit_freshness?: "FRESH" | "STALE" | "UNAVAILABLE";
  expected_pool_creator_address?: string;
};
export type OlpMetricPoint = { timestamp: string; metric_key: string; value: string | null; source_classification: string; completeness: string; na_reason?: string | null };
export type Pool = { pool_address: string; pool_uuid_string: string; created_at: string; creator_address: string; created_tx: string; counterparties: string[]; current_usdc: string | null; inflow_24h: string; outflow_24h: string; net_flow_24h: string; last_activity: string | null; active: boolean; creation_rfq_uuid_string: string | null; creation_parent_quote_uuid_string: string | null };
type Settlement = { timestamp: string; event_type: string; pool_address: string | null; tx_hash: string; party_one: string | null; party_two: string | null; counterparty_addresses?: string[]; party_one_amount: string | null; party_two_amount: string | null; reconciled: boolean | null; pool_uuid_string: string | null; rfq_uuid_string: string | null };
export type RiskMarket = { ticker: string; name: string; long_oi: string; short_oi: string; net_user_exposure: string; implied_olp_exposure: string; imbalance_ratio: string | null; funding_rate_raw: string | null; funding_interval_s: number | null; funding_rate_annualized: string | null; funding_annualized_label: string | null };
export type Risk = { total_oi: string | null; gross_implied_olp_exposure: string | null; core_olp_vault: string | null; vault_to_gross_implied_exposure: string | null; largest_market_imbalance: RiskMarket | null };
export type CursorPage<T> = { items: T[]; page: { limit: number; next_cursor: string | null; has_more: boolean; total?: number; public_window_rows?: number; retention_rows?: number } };

function decimal(value: string | null | undefined): Decimal | null {
  if (value === null || value === undefined || value === "") return null;
  try { return new Decimal(value); } catch { return null; }
}

function money(value: string | null | undefined): string {
  const parsed = decimal(value);
  if (!parsed) return "N/A";
  const abs = parsed.abs();
  const units: Array<[Decimal, string]> = [[new Decimal("1e9"), "B"], [new Decimal("1e6"), "M"], [new Decimal("1e3"), "K"]];
  for (const [unit, suffix] of units) if (abs.greaterThanOrEqualTo(unit)) return `${parsed.isNegative() ? "-" : ""}$${abs.div(unit).toDecimalPlaces(2).toFixed()}${suffix}`;
  return `${parsed.isNegative() ? "-" : ""}$${abs.toDecimalPlaces(2).toFixed()}`;
}

function signedMoney(value: string | null | undefined): string {
  const parsed = decimal(value);
  if (!parsed) return value === "0" ? "$0.00" : "N/A";
  return `${parsed.greaterThan(0) ? "+" : ""}${money(parsed.toFixed())}`;
}

function settlementKey(event: Settlement, index: number): string {
  return [
    event.tx_hash,
    event.event_type,
    event.pool_address,
    event.party_one,
    event.party_two,
    event.party_one_amount,
    event.party_two_amount,
    event.timestamp,
    index,
  ].join(":");
}

function percent(value: string | null | undefined, alreadyPercent = false): string {
  const parsed = decimal(value);
  if (!parsed) return value === "0" ? "0.00%" : "N/A";
  return `${(alreadyPercent ? parsed : parsed.mul(100)).toDecimalPlaces(2).toFixed()}%`;
}

function chartNumber(value: string | null): number | null {
  const parsed = decimal(value);
  if (!parsed || !parsed.isFinite() || parsed.abs().greaterThan("1e18")) return null;
  return parsed.toNumber();
}

function SourceBadge({ children }: { children: string }) {
  const { pick } = useLanguage();
  const tone = children === "ONCHAIN_VERIFIED" ? "good" : children === "OFFICIAL_API" ? "info" : children === "DERIVED" ? "warning" : "muted";
  const label = children === "ONCHAIN_VERIFIED" ? pick("链上核验", "On-chain verified") : children === "OFFICIAL_API" ? pick("官方 API", "Official API") : children === "DERIVED" ? pick("推导计算", "Derived") : pick("实验研究", "Experimental");
  return <span title={children}><StatusBadge tone={tone}>{label}</StatusBadge></span>;
}

function CopyableAuditId({ value, label }: { value: string; label: string }) {
  return <span className="olp-copy-value"><span>{value}</span><button type="button" title={label} aria-label={label} onClick={() => { void navigator.clipboard.writeText(value).catch(() => undefined); }}>{label}</button></span>;
}

function OlpChart({ points, keys, labels }: { points: OlpMetricPoint[]; keys: string[]; labels: Record<string, string> }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    const timestamps = Array.from(new Set(points.map((point) => point.timestamp))).sort();
    const lookup = new Map(points.map((point) => [`${point.timestamp}:${point.metric_key}`, point.value]));
    const palette = ["#9472c5", "#aa83cf", "#4a9c7c", "#bb914c"];
    chart.setOption({
      animationDuration: 350,
      backgroundColor: "transparent",
      grid: { left: 18, right: 20, top: 42, bottom: 30, containLabel: true },
      legend: { top: 8, textStyle: { color: "#89a0b3" } },
      tooltip: { trigger: "axis", backgroundColor: "#1a1e26", borderColor: "#343b49", textStyle: { color: "#eceef4" }, valueFormatter: (value: unknown) => money(String(value)) },
      xAxis: { type: "category", data: timestamps.map((value) => value.slice(5, 16).replace("T", " ")), axisLabel: { color: "#7890a2" }, axisLine: { lineStyle: { color: "#343b49" } } },
      yAxis: { type: "value", scale: true, axisLabel: { color: "#7890a2", formatter: (value: number) => money(String(value)) }, splitLine: { lineStyle: { color: "#303540" } } },
      series: keys.map((key, index) => ({ name: labels[key] ?? key, type: "line", showSymbol: timestamps.length < 16, connectNulls: false, data: timestamps.map((timestamp) => chartNumber(lookup.get(`${timestamp}:${key}`) ?? null)), lineStyle: { width: 2, color: palette[index] }, itemStyle: { color: palette[index] } })),
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [keys, labels, points]);
  return <div className="olp-chart" ref={ref} />;
}

async function read<T>(path: string, preferCache: boolean): Promise<T> {
  const response = await cachedApiFetch(`${API_BASE}${path}`, {}, { preferCache });
  if (!response.ok) throw new Error(`${response.status}`);
  return (await response.json() as Envelope<T>).data;
}

export type OlpView = "overview" | "settlements" | "olp" | "exposure";

export type OlpOverviewInitialData = {
  view: OlpView;
  overview: OlpOverview;
  tvl?: OlpMetricPoint[];
  flows?: OlpMetricPoint[];
  riskHistory?: OlpMetricPoint[];
  pools?: Pool[];
  poolPage?: CursorPage<Pool>["page"];
  risk?: Risk;
  markets?: RiskMarket[];
};

export function OlpMonitor({ view, initialData = null, initialError = null }: { view: OlpView; initialData?: OlpOverviewInitialData | null; initialError?: string | null }) {
  const { pick } = useLanguage();
  const [overview, setOverview] = useState<OlpOverview | null>(initialData?.overview ?? null);
  const [tvl, setTvl] = useState<OlpMetricPoint[]>(initialData?.tvl ?? []);
  const [flows, setFlows] = useState<OlpMetricPoint[]>(initialData?.flows ?? []);
  const [riskHistory, setRiskHistory] = useState<OlpMetricPoint[]>(initialData?.riskHistory ?? []);
  const [pools, setPools] = useState<Pool[]>(initialData?.pools ?? []);
  const [poolSearchDraft, setPoolSearchDraft] = useState("");
  const [poolSearch, setPoolSearch] = useState("");
  const [poolSort, setPoolSort] = useState<"balance" | "created">("balance");
  const [poolCursor, setPoolCursor] = useState<string | null>(null);
  const [poolCursorHistory, setPoolCursorHistory] = useState<Array<string | null>>([]);
  const [poolPage, setPoolPage] = useState<CursorPage<Pool>["page"] | null>(initialData?.poolPage ?? null);
  const [transferEvents, setTransferEvents] = useState<Settlement[]>([]);
  const [poolCreatedEvents, setPoolCreatedEvents] = useState<Settlement[]>([]);
  const [transferPage, setTransferPage] = useState<CursorPage<Settlement>["page"] | null>(null);
  const [poolCreatedPage, setPoolCreatedPage] = useState<CursorPage<Settlement>["page"] | null>(null);
  const [transferCursor, setTransferCursor] = useState<string | null>(null);
  const [poolCreatedCursor, setPoolCreatedCursor] = useState<string | null>(null);
  const [transferCursorHistory, setTransferCursorHistory] = useState<Array<string | null>>([]);
  const [poolCreatedCursorHistory, setPoolCreatedCursorHistory] = useState<Array<string | null>>([]);
  const [ledgerSearchDraft, setLedgerSearchDraft] = useState("");
  const [ledgerSearch, setLedgerSearch] = useState("");
  const [settlementView, setSettlementView] = useState<"pools" | "transfers" | "pool_created">("pools");
  const [risk, setRisk] = useState<Risk | null>(initialData?.risk ?? null);
  const [markets, setMarkets] = useState<RiskMarket[]>(initialData?.markets ?? []);
  const [error, setError] = useState<string | null>(initialError);
  const loadedKeys = useRef(new Set<string>());
  const initializedFromServer = useRef(initialData?.view === view && !initialError);

  const refreshOverview = useCallback(async (preferCache = true) => {
    const [o, t] = await Promise.all([
      read<OlpOverview>("/api/v1/olp/overview", preferCache),
      read<OlpMetricPoint[]>("/api/v1/olp/tvl/history?days=30", preferCache),
    ]);
    setOverview(o); setTvl(t);
  }, []);

  const refreshOlp = useCallback(async (preferCache = true) => {
    const [o, t, f] = await Promise.all([
      read<OlpOverview>("/api/v1/olp/overview", preferCache),
      read<OlpMetricPoint[]>("/api/v1/olp/tvl/history?days=30", preferCache),
      read<OlpMetricPoint[]>("/api/v1/olp/flows?days=30", preferCache),
    ]);
    setOverview(o); setTvl(t); setFlows(f);
  }, []);

  const refreshSettlement = useCallback(async (preferCache = true) => {
    const o = await read<OlpOverview>("/api/v1/olp/overview", preferCache);
    setOverview(o);
    if (settlementView === "pools") {
      const params = new URLSearchParams({ limit: "50", sort: poolSort });
      if (poolSearch.trim()) params.set("search", poolSearch.trim());
      if (poolCursor) params.set("cursor", poolCursor);
      const page = await read<CursorPage<Pool>>(`/api/v1/olp/pools?${params}`, preferCache);
      setPools(page.items); setPoolPage(page.page);
      return;
    }
    const eventType = settlementView === "transfers" ? "olp_to_pool_transfer" : "pool_created";
    const params = new URLSearchParams({ event_type: eventType, limit: "50" });
    if (ledgerSearch) params.set("search", ledgerSearch);
    const activeCursor = settlementView === "transfers" ? transferCursor : poolCreatedCursor;
    if (activeCursor) params.set("cursor", activeCursor);
    const page = await read<CursorPage<Settlement>>(`/api/v1/olp/settlements?${params}`, preferCache);
    if (settlementView === "transfers") {
      setTransferEvents(page.items); setTransferPage(page.page);
    } else {
      setPoolCreatedEvents(page.items); setPoolCreatedPage(page.page);
    }
  }, [ledgerSearch, poolCreatedCursor, poolCursor, poolSearch, poolSort, settlementView, transferCursor]);

  const refreshRisk = useCallback(async (preferCache = true) => {
    const [o, r, m, rh] = await Promise.all([
      read<OlpOverview>("/api/v1/olp/overview", preferCache),
      read<Risk>("/api/v1/olp/risk", preferCache),
      read<CursorPage<RiskMarket>>("/api/v1/olp/risk/markets?limit=50", preferCache),
      read<OlpMetricPoint[]>("/api/v1/olp/risk/history?days=30", preferCache),
    ]);
    setOverview(o); setRisk(r); setMarkets(m.items); setRiskHistory(rh);
  }, []);

  const activeKey = view === "settlements"
    ? `settlement:${settlementView}:${poolSort}:${poolSearch}:${poolCursor ?? ""}:${ledgerSearch}:${transferCursor ?? ""}:${poolCreatedCursor ?? ""}`
    : view;
  const refreshActive = useCallback(async (preferCache = false) => {
    try {
      if (view === "overview") await refreshOverview(preferCache);
      else if (view === "settlements") await refreshSettlement(preferCache);
      else if (view === "olp") await refreshOlp(preferCache);
      else await refreshRisk(preferCache);
      loadedKeys.current.add(activeKey);
      setError(null);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "UNKNOWN");
    }
  }, [activeKey, refreshOlp, refreshOverview, refreshRisk, refreshSettlement, view]);

  useEffect(() => {
    if (initializedFromServer.current) {
      initializedFromServer.current = false;
      loadedKeys.current.add(activeKey);
      return;
    }
    if (loadedKeys.current.has(activeKey)) return;
    void refreshActive(true);
  }, [activeKey, refreshActive]);
  // The route-specific effect performs an immediate recovery fetch when SSR data
  // is missing. Polling therefore always waits one full interval and never
  // duplicates the first request during hydration.
  useVisiblePolling(() => refreshActive(false), true);

  const status = overview?.publication_status ?? "BACKFILLING";
  const eventPage = settlementView === "transfers" ? transferPage : poolCreatedPage;
  const eventCursorHistory = settlementView === "transfers" ? transferCursorHistory : poolCreatedCursorHistory;
  const labels = useMemo(() => ({ onchain_verified_tvl: pick("链上结算池 TVL", "On-chain Settlement Pool TVL"), official_tvl: pick("官方结算池 TVL", "Official Settlement Pool TVL"), core_olp_vault: pick("Core OLP 金库余额（单列）", "Core OLP Vault Balance (separate)"), core_olp_injection_24h: pick("已确认 Core OLP 注入 Pool（24H）", "Verified Core OLP → Pool (24H)"), unverified_source_injection_24h: pick("来源未核实的 Pool 注资（滚动 24H）", "Unverified-source Pool Funding (rolling 24H)"), pool_to_core_olp_24h: pick("Pool 回流 Core OLP（24H）", "Pool → Core OLP Return (24H)"), net_pool_deployment_24h: pick("Core OLP 对 Pool 的净投入（24H）", "Core OLP Net Deployment to Pools (24H)"), external_capital_inflow_24h: pick("非 Pool 地址流入 Core OLP（24H）", "Non-Pool Inflow to Core OLP (24H)"), external_capital_outflow_24h: pick("Core OLP 流向非 Pool 地址（24H）", "Core OLP Outflow to Non-Pool Addresses (24H)"), external_net_contribution_24h: pick("Core OLP 外部净流入（24H）", "Core OLP External Net Inflow (24H)"), core_olp_vault_change_24h: pick("Core OLP 余额变化（24H）", "Core OLP Balance Change (24H)"), gross_implied_olp_exposure: pick("推定 OLP 总方向敞口", "Gross Implied OLP Directional Exposure"), total_oi: pick("官方双边总 OI（含 OLP 对手方）", "Official Two-sided OI (incl. OLP counterparty)") }), [pick]);
  const hasSourceClassification = overview !== null && Object.prototype.hasOwnProperty.call(overview, "unverified_source_injection_24h");
  const netDeploymentValue = hasSourceClassification ? overview?.net_pool_deployment_24h : null;
  const netDeploymentReason = overview?.metric_status?.net_pool_deployment_24h?.na_reason
    ?? (hasSourceClassification ? null : "SOURCE_CLASSIFICATION_PENDING");
  const unclassifiedUserDeposits = decimal(
    overview?.user_deposit_unclassified_usdc_yesterday,
  );
  const hasUnclassifiedUserDeposits = Boolean(
    unclassifiedUserDeposits?.greaterThan(0),
  );
  const userDepositValidation = hasUnclassifiedUserDeposits
    ? "PARTIAL"
    : (overview?.user_deposit_completeness ?? undefined);
  const userDepositDetail = {
    zh: overview?.user_deposit_usdc_yesterday == null
      ? `数据日 ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.user_deposit_na_reason ?? "USER_DEPOSIT_BACKFILL_INCOMPLETE"} · ${overview?.user_deposit_freshness ?? "UNAVAILABLE"}`
      : `数据日 ${overview.settlement_activity_day_utc} UTC · ${overview.user_deposit_event_count_yesterday ?? 0} 笔 · ${overview.user_deposit_source_addresses_yesterday ?? 0} 个用户侧地址${hasUnclassifiedUserDeposits ? ` · 已核验部分，另有 ${money(overview.user_deposit_unclassified_usdc_yesterday)} 未分类` : " · 普通入金已完整分类"} · ${overview.user_deposit_freshness ?? "UNAVAILABLE"} · 更新 ${utcTimestamp(overview.user_deposit_last_updated_at)}`,
    en: overview?.user_deposit_usdc_yesterday == null
      ? `Data day ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.user_deposit_na_reason ?? "USER_DEPOSIT_BACKFILL_INCOMPLETE"} · ${overview?.user_deposit_freshness ?? "UNAVAILABLE"}`
      : `Data day ${overview.settlement_activity_day_utc} UTC · ${overview.user_deposit_event_count_yesterday ?? 0} transfers · ${overview.user_deposit_source_addresses_yesterday ?? 0} user-side addresses${hasUnclassifiedUserDeposits ? ` · verified portion; ${money(overview.user_deposit_unclassified_usdc_yesterday)} remains unclassified` : " · ordinary deposits fully classified"} · ${overview.user_deposit_freshness ?? "UNAVAILABLE"} · updated ${utcTimestamp(overview.user_deposit_last_updated_at)}`,
  };
  const snapshotFreshness = dataFreshness({ retrieved_at: overview?.timestamp }, 15 * 60_000);

  return <>
    <div className="olp-status-strip"><SourceBadge>ONCHAIN_VERIFIED</SourceBadge><SourceBadge>OFFICIAL_API</SourceBadge><SourceBadge>DERIVED</SourceBadge><SourceBadge>EXPERIMENTAL</SourceBadge><StatusBadge tone="info">{pick("OLP 核心账本", "OLP core ledger")}</StatusBadge><span>LAST_UPDATED_AT {utcTimestamp(snapshotFreshness.lastUpdatedAt)}</span><StatusBadge tone={snapshotFreshness.status === "FRESH" ? "good" : "warning"}>{snapshotFreshness.status}</StatusBadge><span>{pick("当前发布状态", "Publication state")}</span><StatusBadge tone={status === "READY_FOR_TEST_PUBLICATION" ? "good" : "warning"}>{status}</StatusBadge></div>
    {error && <div className="market-alert"><strong>REFRESH_FAILED</strong><span>{pick("保留最后成功数据；API 暂时不可用。", "Keeping the last successful view; API is temporarily unavailable.")} · {error}</span></div>}
    {view === "overview" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid">
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "链上结算池 TVL", en: "On-chain Settlement Pool TVL" }} definition={{ zh: "同一 Arbitrum 区块中全部已发现 Settlement Pool 的原生 USDC 余额之和，不包含 Core OLP 金库。", en: "Sum of native USDC held by every discovered Settlement Pool at one Arbitrum block. The Core OLP Vault is excluded." }} value={money(overview?.onchain_verified_tvl)} detail={{ zh: "仅 Settlement Pools · 不含 Core OLP Vault", en: "Settlement Pools only · excludes Core OLP Vault" }} tone="good" validation={status} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "官方 API", en: "Official API" }} label={{ zh: "官方结算池 TVL", en: "Official Settlement Pool TVL" }} definition={{ zh: "Variational /metadata/stats 的 tvl 字段，与链上全部 Settlement Pools 的 USDC 余额合计采用同一核验口径；不包含 Core OLP 金库余额。", en: "The Variational /metadata/stats tvl field uses the same verification scope as the on-chain USDC balance sum across all Settlement Pools. It excludes the Core OLP Vault balance." }} value={money(overview?.official_tvl)} detail={{ zh: "Settlement Pools 口径 · 不含 Core OLP 金库", en: "Settlement Pools scope · excludes Core OLP Vault" }} tone="info" validation={status} meta="OFFICIAL API · ALIGNED SCOPE" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "链上 Pool TVL − 官方 TVL", en: "On-chain Pool TVL − Official TVL" }} definition={{ zh: "同口径比较链上 Settlement Pools 的 USDC 余额合计与官方 API TVL。差值可能来自链上快照和 API 抓取时间不完全一致；它不是安全评分。", en: "Like-for-like comparison of the on-chain USDC balance sum across Settlement Pools and official API TVL. A difference may result from non-identical snapshot times and is not a safety score." }} value={signedMoney(overview?.tvl_difference)} detail={{ zh: `同口径差异 ${percent(overview?.tvl_difference_pct, true)} · 非安全评分`, en: `${percent(overview?.tvl_difference_pct, true)} like-for-like difference · not a safety score` }} tone="muted" validation={status} meta="DERIVED · ALIGNED SCOPE" />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "Core OLP 金库余额", en: "Core OLP Vault Balance" }} value={money(overview?.core_olp_vault)} detail={{ zh: "独立指标 · 不属于结算池 TVL 口径", en: "Separate metric · outside the Settlement Pool TVL scope" }} tone="info" validation={status} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "Core OLP 外部净流入（24H）", en: "Core OLP External Net Inflow (24H)" }} definition={{ zh: "所有非 Settlement Pool 地址流入 Core OLP 的 USDC，减去 Core OLP 流向非 Pool 地址的 USDC。只表示资金方向，不等于利润或已确认用户充值。", en: "USDC entering Core OLP from non-Settlement-Pool addresses minus USDC leaving Core OLP to non-Pool addresses. It shows fund direction, not profit or verified user deposits." }} value={signedMoney(overview?.external_net_contribution_24h)} detail={{ zh: "非 Pool 地址流入减流出 · 不等于利润或用户净充值", en: "Non-Pool inflows minus outflows · not profit or verified net user deposits" }} tone="muted" validation={overview?.metric_status?.external_net_contribution_24h?.completeness} meta="DERIVED FROM ON-CHAIN" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "推定 OLP 总方向敞口", en: "Gross Implied OLP Directional Exposure" }} definition={{ zh: "逐市场计算用户多头 OI 与空头 OI 的差额绝对值，再求和。它是 OLP 内部方向敞口的推断，不是已观测到的外部对冲仓位。", en: "Sum of the absolute difference between user long and short OI in each market. It infers OLP internal directional exposure and is not an observed external hedge position." }} value={money(overview?.gross_implied_olp_exposure)} detail={{ zh: "用户多空失衡绝对值之和 · 非实际外部对冲仓位", en: "Sum of absolute user OI imbalances · not an actual external hedge" }} tone="warning" validation={status} meta="DERIVED" />
      </div>
      {!overview?.onchain_verified_tvl && <EmptyState title={{ zh: "链上回填尚未完成", en: "Chain backfill is incomplete" }} reason={{ zh: "在 Factory Pool 数、完整 Multicall 和抽样对账通过前，不发布 Verified TVL。", en: "Verified TVL remains unpublished until Factory count, complete Multicall and sampled reconciliation pass." }} />}
      <div className="olp-chart-grid">
        <Panel title={{ zh: "链上结算池 TVL、官方结算池 TVL 与 Core OLP 金库", en: "On-chain and Official Settlement Pool TVL, plus Core OLP Vault" }} sub={{ zh: "链上与 API TVL 均为 Settlement Pools 口径；Core OLP 金库独立展示，不计入两者", en: "On-chain and API TVL both use the Settlement Pools scope. The Core OLP Vault is shown separately and excluded from both" }} className="span-2"><OlpChart points={tvl} keys={["onchain_verified_tvl", "official_tvl", "core_olp_vault"]} labels={labels} /></Panel>
      </div>
      <div className="olp-route-cards">
        <Link href="/dex/variational/settlements"><span>01</span><strong>{pick("结算账本", "Settlement Ledger")}</strong><small>{pick("查询 Pool、资金转账与创建事件", "Query Pools, fund transfers and creation events")}</small></Link>
        <Link href="/dex/variational/onchain/olp"><span>02</span><strong>{pick("OLP 资金核验", "OLP Capital Verification")}</strong><small>{pick("查看余额、部署、回流和 30 日历史", "Review balances, deployment, returns and 30-day history")}</small></Link>
        <Link href="/dex/variational/onchain/exposure"><span>03</span><strong>{pick("风险敞口", "Exposure")}</strong><small>{pick("查看用户 OI 失衡与推定 OLP 敞口", "Review user OI imbalance and implied OLP exposure")}</small></Link>
      </div>
    </div>}

    {view === "olp" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid">
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "Core OLP 金库", en: "Core OLP Vault" }} value={money(overview?.core_olp_vault)} detail={{ zh: "独立链上 USDC 余额 · 不计入核验 TVL", en: "Separate on-chain USDC balance · excluded from verified TVL" }} tone="info" validation={status} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "金库余额变化（24H）", en: "Vault Balance Change (24H)" }} value={signedMoney(overview?.core_olp_vault_change_24h)} detail={{ zh: "当前 Core OLP 余额减 24 小时前余额；包含全部链上资金变化", en: "Current Core OLP balance minus its balance 24 hours earlier; includes all on-chain movements" }} tone="muted" validation={overview?.metric_status?.core_olp_vault_change_24h?.completeness} meta="DERIVED" />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "非 Pool 地址流入 Core OLP（24H）", en: "Non-Pool Inflow to Core OLP (24H)" }} value={money(overview?.external_capital_inflow_24h)} detail={{ zh: "所有非 Settlement Pool 地址转入官方 Core OLP 地址的 USDC", en: "USDC sent from any non-Settlement-Pool address to the official Core OLP address" }} validation={overview?.metric_status?.external_capital_inflow_24h?.completeness} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "Core OLP 流向非 Pool 地址（24H）", en: "Core OLP Outflow to Non-Pool Addresses (24H)" }} value={money(overview?.external_capital_outflow_24h)} detail={{ zh: "官方 Core OLP 地址转向非 Settlement Pool 地址的 USDC", en: "USDC sent by the official Core OLP address to non-Settlement-Pool addresses" }} validation={overview?.metric_status?.external_capital_outflow_24h?.completeness} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "Core OLP 外部净流入（24H）", en: "Core OLP External Net Inflow (24H)" }} definition={{ zh: "非 Pool 地址流入 Core OLP 的 USDC 减去反方向流出。正数表示净流入，负数表示净流出；无法仅凭转账确认是团队、用户还是运营资金。", en: "Non-Pool USDC inflow to Core OLP minus the reverse outflow. Positive means net inflow and negative means net outflow; transfers alone cannot identify team, user or operational capital." }} value={signedMoney(overview?.external_net_contribution_24h)} detail={{ zh: "外部流入减外部流出 · 不代表利润或已确认用户充值", en: "External inflow minus outflow · not profit or verified user deposits" }} tone="muted" validation={overview?.metric_status?.external_net_contribution_24h?.completeness} meta="DERIVED FROM ON-CHAIN" />
        <MetricCard source={{ zh: "链上日快照", en: "On-chain daily snapshot" }} label={{ zh: "已核验用户存入（昨日）", en: "Verified User Deposits (Yesterday)" }} definition={{ zh: "上一完整 UTC 自然日内，成功调用 Variational Oracle 的 depositUSDC、调用参数 sender 与该 Pool 已注册用户侧参与方一致，并且同交易存在一笔金额完全一致的 Arbitrum 原生 USDC 转入。当前仅覆盖普通 depositUSDC 入金，不包含 Atomic 等其他渠道。", en: "Native Arbitrum USDC entering a registered Settlement Pool during the previous complete UTC day where a successful Variational Oracle depositUSDC call names the Pool's registered user-side participant and the same transaction contains one exact matching transfer. Coverage is limited to ordinary depositUSDC funding and excludes Atomic or other channels." }} value={money(overview?.user_deposit_usdc_yesterday)} detail={userDepositDetail} validation={userDepositValidation} meta="ONCHAIN VERIFIED · ORDINARY DEPOSIT" />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "Pool → OLP 回流（24H）", en: "Pool → OLP Return (24H)" }} value={money(overview?.pool_to_core_olp_24h)} detail={{ zh: "Settlement Pools 返回 Core OLP 的 USDC", en: "USDC returned from Settlement Pools to the Core OLP Vault" }} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "Core OLP 对 Pool 的净投入（24H）", en: "Core OLP Net Deployment to Pools (24H)" }} definition={{ zh: "已确认由 Core OLP 注入 Settlement Pools 的 USDC，减去 Pools 回流 Core OLP 的 USDC。正数表示净投入 Pool，负数表示净回收；不等于利润或用户平仓。", en: "Verified Core OLP USDC sent to Settlement Pools minus USDC returned from Pools. Positive means net deployment and negative means net recovery; it is not profit or user position closure." }} value={signedMoney(netDeploymentValue)} detail={{ zh: netDeploymentReason ? `暂停计算 · ${netDeploymentReason}` : "Core OLP → Pool 减 Pool → Core OLP · 不等于利润", en: netDeploymentReason ? `Calculation paused · ${netDeploymentReason}` : "Core OLP → Pool minus Pool → Core OLP · not profit" }} tone="muted" validation={netDeploymentReason ? "PARTIAL" : undefined} meta={netDeploymentReason ? "DERIVED · PARTIAL" : "DERIVED"} />
      </div>
      <div className="olp-chart-grid">
        <Panel title={{ zh: "Core OLP 金库与链上结算池 TVL", en: "Core OLP Vault and On-chain Settlement Pool TVL" }} sub={{ zh: "两个独立口径：Core OLP 金库不计入 Settlement Pools TVL", en: "Two separate scopes: the Core OLP Vault is excluded from Settlement Pools TVL" }} className="span-2"><OlpChart points={tvl} keys={["onchain_verified_tvl", "core_olp_vault"]} labels={labels} /></Panel>
        <Panel title={{ zh: "Core OLP 外部资金流（24H）", en: "Core OLP External Capital Flows (24H)" }} sub={{ zh: "排除 Settlement Pool 对手方；外部净注资不代表利润或已确认用户充值", en: "Settlement Pool counterparties are excluded; external net contribution is not profit or verified user deposits" }} className="span-2"><OlpChart points={flows} keys={["external_capital_inflow_24h", "external_capital_outflow_24h", "external_net_contribution_24h"]} labels={labels} /></Panel>
        <Panel title={{ zh: "来源未核实的 Pool 注资与 Pool 回流（滚动 24H）", en: "Unverified-source Pool Funding and Pool Returns (rolling 24H)" }} sub={{ zh: "滚动曲线中的注资来源尚未完成身份分类，不等于上方已核验的普通用户 depositUSDC 日快照", en: "Funding sources in this rolling series remain unclassified and are not the verified ordinary-user depositUSDC daily snapshot shown above" }} className="span-2"><OlpChart points={flows} keys={["unverified_source_injection_24h", "pool_to_core_olp_24h"]} labels={labels} /></Panel>
      </div>
      <div className="olp-crosslinks"><Link href="/dex/variational/settlements">{pick("进入结算账本查看 Pool 明细 →", "Open the Settlement Ledger for Pool details →")}</Link><a href="/api/v1/olp/user-deposits" target="_blank" rel="noreferrer">{pick("查看已核验入金证据 ↗", "View verified deposit evidence ↗")}</a><Link href="/dex/variational/onchain#methodology">{pick("查看方法与限制 →", "Review methodology and limitations →")}</Link></div>
    </div>}

    {view === "settlements" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid">
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "结算池数量", en: "Settlement Pools" }} value={`${overview?.total_pools ?? 0} ${pick("个 Pool", "Pool addresses")}`} detail={{ zh: `余额快照同窗数量${overview?.pending_pool_balance_count ? ` · ${overview.pending_pool_balance_count} 个新 Pool 待下轮余额快照` : ""}`, en: `Time-aligned balance snapshot${overview?.pending_pool_balance_count ? ` · ${overview.pending_pool_balance_count} new pools pending the next snapshot` : ""}` }} meta={overview?.snapshot_block_number ? `ONCHAIN VERIFIED · BLOCK ${overview.snapshot_block_number}` : "ONCHAIN VERIFIED"} />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "昨日新增 Pool", en: "New Pools Yesterday" }} value={overview?.new_pool_addresses_yesterday == null ? "N/A" : `${overview.new_pool_addresses_yesterday} ${pick("个 Pool", "Pools")}`} detail={{ zh: overview?.new_pool_addresses_yesterday == null ? `数据日 ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.settlement_activity_na_reason ?? "DAILY_SNAPSHOT_INCOMPLETE"}` : `数据日 ${overview.settlement_activity_day_utc} UTC · 新建 Pool 去重计数`, en: overview?.new_pool_addresses_yesterday == null ? `Data day ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.settlement_activity_na_reason ?? "DAILY_SNAPSHOT_INCOMPLETE"}` : `Data day ${overview.settlement_activity_day_utc} UTC · unique newly created Pools` }} meta={overview?.settlement_activity_completeness === "PASS" ? "ONCHAIN VERIFIED · UTC DAY" : "NOT_TESTED · UTC DAY"} />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "昨日活跃 Pool", en: "Active Pools Yesterday" }} definition={{ zh: "上一完整 UTC 自然日中发生注资或回流的唯一 Settlement Pool 数量；不是唯一用户数。", en: "Unique Settlement Pools with funding or return activity during the previous complete UTC day. It is not a unique-user count." }} value={overview?.active_pool_addresses_yesterday == null ? "N/A" : `${overview.active_pool_addresses_yesterday} ${pick("个 Pool", "Pools")}`} detail={{ zh: overview?.active_pool_addresses_yesterday == null ? `数据日 ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.settlement_activity_na_reason ?? "DAILY_SNAPSHOT_INCOMPLETE"}` : `数据日 ${overview.settlement_activity_day_utc} UTC · 不是用户地址数量`, en: overview?.active_pool_addresses_yesterday == null ? `Data day ${overview?.settlement_activity_day_utc ?? "N/A"} UTC · ${overview?.settlement_activity_na_reason ?? "DAILY_SNAPSHOT_INCOMPLETE"}` : `Data day ${overview.settlement_activity_day_utc} UTC · not a user-address count` }} meta={overview?.settlement_activity_completeness === "PASS" ? "DERIVED · UTC DAY" : "NOT_TESTED · UTC DAY"} />
        <MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "结算池 TVL", en: "Settlement Pool TVL" }} value={money(overview?.settlement_pool_tvl)} detail={{ zh: "完整同区块 Multicall · 与核验 TVL 同口径", en: "Complete same-block Multicall · same scope as verified TVL" }} meta="ONCHAIN VERIFIED" />
        <MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "Core OLP 外部净流入（24H）", en: "Core OLP External Net Inflow (24H)" }} value={signedMoney(overview?.external_net_contribution_24h)} detail={{ zh: "非 Pool 流入减流出 · 不等于用户净充值", en: "Non-Pool inflows minus outflows · not verified net user deposits" }} validation={overview?.metric_status?.external_net_contribution_24h?.completeness} meta="DERIVED FROM ON-CHAIN" />
        <MetricCard source={{ zh: "链上日快照", en: "On-chain daily snapshot" }} label={{ zh: "已核验用户存入（昨日）", en: "Verified User Deposits (Yesterday)" }} definition={{ zh: "上一完整 UTC 自然日内，成功调用 Variational Oracle 的 depositUSDC、调用参数 sender 与该 Pool 已注册用户侧参与方一致，并且同交易存在一笔金额完全一致的 Arbitrum 原生 USDC 转入。当前仅覆盖普通 depositUSDC 入金，不包含 Atomic 等其他渠道。", en: "Native Arbitrum USDC entering a registered Settlement Pool during the previous complete UTC day where a successful Variational Oracle depositUSDC call names the Pool's registered user-side participant and the same transaction contains one exact matching transfer. Coverage is limited to ordinary depositUSDC funding and excludes Atomic or other channels." }} value={money(overview?.user_deposit_usdc_yesterday)} detail={userDepositDetail} validation={userDepositValidation} meta="ONCHAIN VERIFIED · ORDINARY DEPOSIT" />
      </div>
      <Panel title={{ zh: "资金结算账本", en: "Settlement Ledger" }} sub={{ zh: "通过标签切换用户结算池、资金转账与 Pool 创建事件。开仓/平仓为滚动 24H 资金流代理：注资事件 → Pool 与 Pool → Core OLP 回流；不能证明具体用户仓位事件。", en: "Switch between settlement pools, fund transfers and Pool creation events. Open/close labels are rolling 24H flow proxies for funding events → Pool and Pool → Core OLP returns, not verified user position events." }}>
        <div className="olp-event-tabs olp-settlement-view-tabs" role="tablist" aria-label={pick("资金结算视图", "Settlement views")}>
          <button type="button" role="tab" aria-selected={settlementView === "pools"} className={settlementView === "pools" ? "active" : ""} onClick={() => setSettlementView("pools")}>{pick("用户结算池浏览器", "User Settlement Pool Explorer")}</button>
          <button type="button" role="tab" aria-selected={settlementView === "transfers"} className={settlementView === "transfers" ? "active" : ""} onClick={() => setSettlementView("transfers")}>{pick("资金转账", "Fund Transfers")} <span>{transferPage ? transferPage.total ?? transferEvents.length : "—"}</span></button>
          <button type="button" role="tab" aria-selected={settlementView === "pool_created"} className={settlementView === "pool_created" ? "active" : ""} onClick={() => setSettlementView("pool_created")}>{pick("Pool 创建", "Pool Creation")} <span>{poolCreatedPage ? poolCreatedPage.total ?? poolCreatedEvents.length : "—"}</span></button>
        </div>
        {settlementView === "pools" ? <>
        <form className="filter-bar market-filter" onSubmit={(event) => { event.preventDefault(); setPoolSearch(poolSearchDraft.trim()); setPoolCursor(null); setPoolCursorHistory([]); }}>
          <label className="search-field">{pick("结算池搜索", "Pool search")}<input value={poolSearchDraft} onChange={(event) => setPoolSearchDraft(event.target.value)} maxLength={128} placeholder={pick("用户侧结算地址、交易哈希、Pool 地址或 UUID", "User-side settlement address, transaction hash, Pool address or UUID")} /></label>
          <button className="order-button" type="submit">{pick("搜索", "Search")}</button>
          {poolSearch && <button className="order-button" type="button" onClick={() => { setPoolSearchDraft(""); setPoolSearch(""); setPoolCursor(null); setPoolCursorHistory([]); }}>{pick("清除", "Clear")}</button>}
          <label>{pick("排序", "Sort")}<select value={poolSort} onChange={(event) => { setPoolSort(event.target.value as typeof poolSort); setPoolCursor(null); setPoolCursorHistory([]); }}><option value="balance">{pick("余额", "Balance")}</option><option value="created">{pick("创建时间", "Created")}</option></select></label>
        </form>
        <div className="olp-creator-note"><span>{pick("统一 Pool 创建者", "Canonical Pool Creator")}</span><strong>Core OLP Vault</strong><code>{overview?.expected_pool_creator_address ?? "N/A"}</code><small>{pick("创建者保留在技术信息中；未来出现非预期地址时自动产生告警。", "Creator remains in technical details; any unexpected address automatically raises an alert.")}</small></div>
        <div className="table-scroll"><table><thead><tr><th>{pick("Pool 地址", "Pool address")}</th><th>{pick("当前 USDC 余额", "Current USDC")}</th><th>{pick("资金流入 Pool（24H）", "Fund Inflow to Pool (24H)")}<small className="flow-proxy-label">{pick("开仓保证金代理", "OPEN-MARGIN PROXY")}</small></th><th>{pick("资金从 Pool 回流（24H）", "Fund Return from Pool (24H)")}<small className="flow-proxy-label">{pick("平仓保证金代理", "CLOSE-MARGIN PROXY")}</small></th><th>{pick("Pool 资金净流入（24H）", "Pool Net Inflow (24H)")}</th><th>{pick("最近活动", "Last Activity")}</th><th>{pick("创建时间", "Created")}</th><th>{pick("用户侧结算地址", "User-side settlement address")}<small className="flow-proxy-label">{pick("不一定是连接钱包 EOA", "MAY DIFFER FROM CONNECTED WALLET EOA")}</small></th><th>Pool UUID</th></tr></thead><tbody>{pools.map((pool) => <tr key={pool.pool_address}>
          <td><strong className="mono olp-address-value">{pool.pool_address}</strong><small>{pool.active ? pick("已注册", "Active registry") : pick("未启用", "Inactive")}</small><details className="olp-technical-details"><summary>{pick("技术信息", "Technical IDs")}</summary><dl><div><dt>{pick("创建交易哈希", "Creation transaction")}</dt><dd><CopyableAuditId value={pool.created_tx} label={pick("复制", "Copy")} /></dd></div><div><dt>{pick("创建者", "Creator")}</dt><dd>{pool.creator_address}</dd></div><div><dt>{pick("创建 RFQ UUID", "Creation RFQ UUID")}</dt><dd>{pool.creation_rfq_uuid_string ?? "N/A"}</dd></div><div><dt>{pick("父报价 UUID", "Parent Quote UUID")}</dt><dd>{pool.creation_parent_quote_uuid_string ?? "N/A"}</dd></div></dl></details></td>
          <td>{money(pool.current_usdc)}</td><td>{decimal(pool.inflow_24h)?.isZero() ? pick("24H 无记录", "No record in 24H") : money(pool.inflow_24h)}</td><td>{decimal(pool.outflow_24h)?.isZero() ? pick("24H 无记录", "No record in 24H") : money(pool.outflow_24h)}</td><td>{decimal(pool.net_flow_24h)?.isZero() ? pick("24H 无记录", "No record in 24H") : signedMoney(pool.net_flow_24h)}</td><td>{pool.last_activity?.replace("T", " ").slice(0, 19) ?? "N/A"}</td><td>{pool.created_at?.replace("T", " ").slice(0, 19)} UTC</td>
          <td className="mono olp-address-list">{pool.counterparties.length ? pool.counterparties.map((address) => <span key={address}>{address}</span>) : "N/A"}</td>
          <td className="mono olp-uuid-cell"><CopyableAuditId value={pool.pool_uuid_string} label={pick("复制", "Copy")} /></td>
        </tr>)}</tbody></table></div>
        <div className="pagination-bar"><button disabled={poolCursorHistory.length === 0} onClick={() => { const history = [...poolCursorHistory]; const previous = history.pop() ?? null; setPoolCursorHistory(history); setPoolCursor(previous); }}>← {pick("上一页", "Previous")}</button><span>{pick("每页 50 条 · 游标分页", "50 per page · cursor pagination")}</span><button disabled={!poolPage?.has_more || !poolPage.next_cursor} onClick={() => { setPoolCursorHistory((history) => [...history, poolCursor]); setPoolCursor(poolPage?.next_cursor ?? null); }}>{pick("下一页", "Next")} →</button></div>
        </> : <>
        <div className="olp-ledger-section-head"><h3>{settlementView === "transfers" ? pick("资金转账", "Fund Transfers") : pick("Pool 创建", "Pool Creation")}</h3><p>{pick("数据库滚动保留最新 100,000 条；页面仅显示、分页和搜索其中最新 10,000 条。", "PostgreSQL retains the latest 100,000 rows; the UI displays, paginates and searches only the newest 10,000.")}</p></div>
        <form className="filter-bar market-filter" onSubmit={(event) => { event.preventDefault(); setLedgerSearch(ledgerSearchDraft.trim()); setTransferCursor(null); setPoolCreatedCursor(null); setTransferCursorHistory([]); setPoolCreatedCursorHistory([]); }}>
          <label className="search-field">{pick("事件搜索", "Event search")}<input value={ledgerSearchDraft} onChange={(event) => setLedgerSearchDraft(event.target.value)} maxLength={128} placeholder={pick("用户侧结算地址、交易哈希、Pool 地址或 UUID", "User-side settlement address, transaction hash, Pool address or UUID")} /></label>
          <button className="order-button" type="submit">{pick("搜索最近 1 万条", "Search latest 10,000")}</button>
          {ledgerSearch && <button className="order-button" type="button" onClick={() => { setLedgerSearchDraft(""); setLedgerSearch(""); setTransferCursor(null); setPoolCreatedCursor(null); setTransferCursorHistory([]); setPoolCreatedCursorHistory([]); }}>{pick("清除", "Clear")}</button>}
        </form>
        {settlementView === "transfers" ? <div className="table-scroll olp-ledger-table"><table><thead><tr><th>{pick("时间", "Time")}</th><th>{pick("来源地址", "Source")}</th><th>{pick("Pool 地址", "Pool")}</th><th>{pick("转账金额", "Amount")}</th><th>{pick("对账状态", "Reconciliation")}</th><th>{pick("交易哈希", "Tx")}</th></tr></thead><tbody>{transferEvents.map((event, index) => <tr key={settlementKey(event, index)}><td>{event.timestamp.replace("T", " ").slice(0, 19)}</td><td className="mono olp-ledger-id-cell">{event.party_one ? <CopyableAuditId value={event.party_one} label={pick("复制", "Copy")} /> : "N/A"}</td><td className="mono olp-ledger-id-cell">{event.pool_address ? <CopyableAuditId value={event.pool_address} label={pick("复制", "Copy")} /> : "N/A"}</td><td>{money(event.party_one_amount)}</td><td><StatusBadge tone={event.reconciled === true ? "good" : event.reconciled === false ? "critical" : "muted"}>{event.reconciled === null ? "NOT_TESTED" : event.reconciled ? "PASS" : "FAIL"}</StatusBadge></td><td className="mono olp-ledger-id-cell olp-ledger-hash-cell"><CopyableAuditId value={event.tx_hash} label={pick("复制", "Copy")} /></td></tr>)}</tbody></table>{transferEvents.length === 0 && <EmptyState title={{ zh: "暂无转账事件", en: "No transfer events" }} reason={{ zh: "当前查询窗口内没有 OLPToPoolTransfer。", en: "No OLPToPoolTransfer events are available in the current window." }} />}</div> : <div className="table-scroll olp-ledger-table"><table><thead><tr><th>{pick("时间", "Time")}</th><th>{pick("Pool 地址", "Pool")}</th><th>{pick("用户侧结算地址", "User-side Settlement Address")}<small className="flow-proxy-label">{pick("不一定是连接钱包 EOA", "MAY DIFFER FROM CONNECTED WALLET EOA")}</small></th><th>RFQ UUID</th><th>{pick("交易哈希", "Tx")}</th><th>Pool UUID</th></tr></thead><tbody>{poolCreatedEvents.map((event, index) => { const addresses = event.counterparty_addresses ?? []; return <tr key={settlementKey(event, index)}><td>{event.timestamp.replace("T", " ").slice(0, 19)}</td><td className="mono olp-ledger-id-cell">{event.pool_address ? <CopyableAuditId value={event.pool_address} label={pick("复制", "Copy")} /> : "N/A"}</td><td className="mono olp-address-list">{addresses.length ? addresses.map((address) => <CopyableAuditId key={address} value={address} label={pick("复制", "Copy")} />) : "N/A"}</td><td className="mono olp-ledger-uuid-cell">{event.rfq_uuid_string ?? "N/A"}</td><td className="mono olp-ledger-id-cell olp-ledger-hash-cell"><CopyableAuditId value={event.tx_hash} label={pick("复制", "Copy")} /></td><td className="mono olp-ledger-uuid-cell">{event.pool_uuid_string ?? "N/A"}</td></tr>; })}</tbody></table>{poolCreatedEvents.length === 0 && <EmptyState title={{ zh: "暂无 PoolCreated 事件", en: "No PoolCreated events" }} reason={{ zh: "当前查询窗口内没有新建 Pool。", en: "No new pools are available in the current window." }} />}</div>}
        <div className="pagination-bar"><button disabled={eventCursorHistory.length === 0} onClick={() => { if (settlementView === "transfers") { const history = [...transferCursorHistory]; const previous = history.pop() ?? null; setTransferCursorHistory(history); setTransferCursor(previous); } else { const history = [...poolCreatedCursorHistory]; const previous = history.pop() ?? null; setPoolCreatedCursorHistory(history); setPoolCreatedCursor(previous); } }}>← {pick("上一页", "Previous")}</button><span>{pick(`搜索窗口 ${eventPage?.public_window_rows ?? 10_000} 条 · 匹配 ${eventPage?.total ?? 0} 条`, `Search window ${eventPage?.public_window_rows ?? 10_000} rows · ${eventPage?.total ?? 0} matches`)}</span><button disabled={!eventPage?.has_more || !eventPage.next_cursor} onClick={() => { if (settlementView === "transfers") { setTransferCursorHistory((history) => [...history, transferCursor]); setTransferCursor(eventPage?.next_cursor ?? null); } else { setPoolCreatedCursorHistory((history) => [...history, poolCreatedCursor]); setPoolCreatedCursor(eventPage?.next_cursor ?? null); } }}>{pick("下一页", "Next")} →</button></div>
        </>}
      </Panel>
      <div className="olp-crosslinks"><Link href="/dex/variational/onchain">{pick("查看链上核验总览 →", "Open On-chain Verification Overview →")}</Link><Link href="/dex/variational/onchain/olp">{pick("查看 OLP 资金核验 →", "Open OLP Capital Verification →")}</Link><a href="/api/v1/olp/user-deposits" target="_blank" rel="noreferrer">{pick("查看已核验入金证据 ↗", "View verified deposit evidence ↗")}</a><Link href="/dex/variational/onchain#methodology">{pick("查看方法与数据范围 →", "Review methodology and data scope →")}</Link></div>
    </div>}

    {view === "exposure" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid"><MetricCard source={{ zh: "官方 API", en: "Official API" }} label={{ zh: "官方双边总 OI（含 OLP 对手方）", en: "Official Two-sided OI (incl. OLP counterparty)" }} definition={{ zh: "Variational 官方平台级 OI，包含用户一侧和 OLP 对手方的镜像一侧，因此约为用户未平仓名义金额的两倍，不能与首页用户 OI 直接视为同一口径。", en: "Variational's platform-level OI includes both the user side and the mirrored OLP counterparty side, so it is roughly twice user open notional and is not the same scope as homepage User OI." }} value={money(risk?.total_oi)} detail={{ zh: "用户侧 + OLP 镜像对手方 · 不是唯一用户数", en: "User side + mirrored OLP counterparty · not a user count" }} meta="OFFICIAL API" /><MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "推定 OLP 总方向敞口", en: "Gross Implied OLP Directional Exposure" }} definition={{ zh: "各市场用户多空 OI 差额的绝对值之和；不是已观测的外部对冲仓位。", en: "Sum of absolute user long/short OI imbalances across markets; not an observed external hedge position." }} value={money(risk?.gross_implied_olp_exposure)} detail={{ zh: "用户多空失衡之和 · 非实际外部对冲", en: "Sum of user OI imbalances · not an observed external hedge" }} meta="DERIVED" /><MetricCard source={{ zh: "链上核验", en: "On-chain" }} label={{ zh: "Core OLP 金库余额", en: "Core OLP Vault Balance" }} value={money(risk?.core_olp_vault)} detail={{ zh: "指定地址可验证的原生 USDC", en: "Verifiable native USDC at the designated address" }} meta="ONCHAIN VERIFIED" /><MetricCard source={{ zh: "实验研究", en: "Experimental" }} label={{ zh: "金库余额 ÷ 推定敞口", en: "Vault Balance ÷ Implied Exposure" }} definition={{ zh: "只比较两个数的量级。金库现金不是全部抵押物，推定敞口也不是实际外部仓位，因此不能解释为覆盖率、资本充足率或偿付率。", en: "A scale comparison only. Vault cash is not total collateral and implied exposure is not an observed external position, so this is not a coverage, capital-adequacy or solvency ratio." }} value={percent(risk?.vault_to_gross_implied_exposure)} detail={{ zh: "仅作量级比较 · 不是覆盖率或偿付率", en: "Scale context only · not coverage or solvency" }} tone="muted" meta="EXPERIMENTAL CONTEXT" /><MetricCard source={{ zh: "推导计算", en: "Derived" }} label={{ zh: "单一市场最高多空失衡比例", en: "Largest Single-market OI Imbalance" }} definition={{ zh: "某市场 |多头 OI − 空头 OI| ÷（多头 OI + 空头 OI）的最高值。", en: "Highest value of |Long OI − Short OI| ÷ (Long OI + Short OI) among markets." }} value={risk?.largest_market_imbalance ? percent(risk.largest_market_imbalance.imbalance_ratio) : "N/A"} detail={{ zh: risk?.largest_market_imbalance?.ticker ?? "数据不足", en: risk?.largest_market_imbalance?.ticker ?? "Insufficient data" }} meta="DERIVED" /></div>
      <Panel title={{ zh: "推定方向敞口与官方双边总 OI", en: "Implied Directional Exposure vs Official Two-sided OI" }} sub={{ zh: "两条线口径不同：推定敞口是用户多空失衡，官方 OI 包含 OLP 镜像对手方；前者也不是实际外部对冲仓位", en: "Scopes differ: implied exposure is user long/short imbalance, while official OI includes the mirrored OLP counterparty; the former is not an observed external hedge" }}><OlpChart points={riskHistory} keys={["gross_implied_olp_exposure", "total_oi"]} labels={labels} /></Panel>
      <Panel title={{ zh: "主要敞口市场", en: "Top Exposure Markets" }} sub={{ zh: "按 abs(多头 OI - 空头 OI) 排序", en: "Ranked by abs(Long OI - Short OI)" }}><div className="table-scroll"><table><thead><tr><th>{pick("标的代码", "Ticker")}</th><th>{pick("多头 OI", "Long OI")}</th><th>{pick("空头 OI", "Short OI")}</th><th>{pick("用户净敞口", "Net Users")}</th><th>{pick("推定 OLP 敞口", "Implied OLP")}</th><th>{pick("失衡比例", "Imbalance")}</th><th>{pick("资金费率（年化）", "Funding p.a.")}</th></tr></thead><tbody>{markets.slice(0, 50).map((market) => <tr key={market.ticker}><td><strong>{market.ticker}</strong><small>{market.name}</small></td><td className="oi-long">{money(market.long_oi)}</td><td className="oi-short">{money(market.short_oi)}</td><td>{signedMoney(market.net_user_exposure)}</td><td>{signedMoney(market.implied_olp_exposure)}</td><td>{percent(market.imbalance_ratio)}</td><td>{market.funding_rate_annualized === null ? "N/A" : percent(market.funding_rate_annualized)} <small>{market.funding_annualized_label ?? ""}</small></td></tr>)}</tbody></table></div></Panel>
      <div className="olp-crosslinks"><Link href="/dex/variational/onchain#methodology">{pick("查看公式、来源与限制 →", "Review formulas, sources and limitations →")}</Link></div>
    </div>}

    {view === "overview" && <section id="methodology" className="olp-methodology"><article><SourceBadge>ONCHAIN_VERIFIED</SourceBadge><h2>{pick("链上独立验证", "Independent On-chain Verification")}</h2><p>{pick("链上结算池 TVL 仅为同一 Arbitrum 区块全部 Settlement Pools 的原生 USDC 余额之和；Core OLP 金库独立展示。", "On-chain Settlement Pool TVL is only native USDC held by all Settlement Pools at one Arbitrum block; the Core OLP Vault is shown separately.")}</p></article><article><SourceBadge>OFFICIAL_API</SourceBadge><h2>{pick("官方公开数据", "Official Public Data")}</h2><p>{pick("Variational 公开统计 API 提供 TVL、OI 与 24H 成交额。当前 TVL 与链上 Settlement Pools 的 USDC 余额合计按同一口径核验，不包含 Core OLP 金库。", "The Variational public stats API provides TVL, OI and 24H volume. TVL is verified on the same scope as the on-chain USDC balance sum across Settlement Pools and excludes the Core OLP Vault.")}</p></article><article><SourceBadge>DERIVED</SourceBadge><h2>{pick("确定性计算", "Deterministic Derivation")}</h2><p>{pick("用户净敞口、推定 OLP 敞口、TVL 同口径差值、外部净流入与 Core OLP 对 Pool 的净投入均使用明确分离的口径。", "Net user exposure, implied OLP exposure, the like-for-like TVL difference, external net inflow and Core OLP net deployment to Pools use explicitly separated scopes.")}</p></article><article><SourceBadge>EXPERIMENTAL</SourceBadge><h2>{pick("实验研究层", "Experimental Research Layer")}</h2><p>{pick("不把推断描述成实际仓位、权益、偿付能力或对冲完成度。", "Inferences are never described as actual positions, equity, solvency or hedge completion.")}</p></article><div className="olp-method-warning"><strong>{pick("页面职责与资金方向", "Page roles and fund directions")}</strong><p>{pick("外部流入/流出仅统计官方 Core OLP 地址与非 Settlement Pool 地址之间的原生 USDC 转账。已核验用户存入仅统计上一完整 UTC 日中，同时满足成功 depositUSDC 调用、调用 sender 与 Pool 已注册用户侧参与方一致、且同交易存在金额完全一致的原生 USDC Transfer 的普通入金；tx.from 可能是 Relayer，不用于认定用户。Atomic 等其他渠道尚未纳入。", "External inflows/outflows include only native USDC transfers between the official Core OLP address and non-Settlement-Pool addresses. Verified user deposits include only ordinary funding in the previous complete UTC day where a successful depositUSDC call names a sender registered as that Pool's user-side participant and the same transaction contains one exact native-USDC transfer. tx.from may be a relayer and is not used as user identity. Atomic and other channels are not yet included.")}</p></div><div className="olp-method-warning"><strong>{pick("用户侧地址与仓位可见性", "User-side address and position visibility")}</strong><p>{pick("Omni 的结算池是 User ↔ OLP 双边关系，因此 PoolCreated.otherAddresses 在页面中称为“用户侧结算地址”。当前公开链上事件仍不含可直接核验的标的、方向、数量或开仓价。", "Omni Settlement Pools are bilateral User ↔ OLP relationships, so PoolCreated.otherAddresses are shown as user-side settlement addresses. Current public on-chain events still do not directly expose instrument, side, quantity or entry price.")}</p></div><div className="olp-method-warning"><strong>{pick("核心账本范围", "Core-ledger scope")}</strong><p>{pick("为控制数据库、CPU 与 RPC 压力，核心事件与 Core OLP 外部流明细各滚动保留最多 100,000 条；普通用户入金逐笔证据保留 35 天，日快照保留最近 30 个完整 UTC 日。页面请求不访问 RPC。", "To control database, CPU and RPC load, core events and compact Core OLP external-flow evidence each retain at most 100,000 rows. Ordinary user-deposit evidence is retained for 35 days and daily snapshots for 30 complete UTC days. Page requests never call the RPC.")}</p></div><div className="olp-method-warning"><strong>{pick("口径限制", "Scope limitations")}</strong><p>{pick("事件名 OLPToPoolTransfer 不证明来源地址是官方 Core OLP；Pool 余额不等于 OLP 权益；普通用户入金不代表全部入金渠道；推定 OLP 敞口不等于实际外部对冲；金库余额 / 敞口不等于偿付率。", "The OLPToPoolTransfer event name does not prove that its source is the official Core OLP; Pool balance is not OLP equity; ordinary user deposits do not represent every funding channel; implied OLP exposure is not an actual external hedge; and vault / exposure is not a solvency ratio.")}</p></div></section>}
  </>;
}
