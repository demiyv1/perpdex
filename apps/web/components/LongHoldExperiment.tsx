"use client";

import { echarts } from "@/lib/echarts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "./Language";
import { StatusBadge } from "./UI";

type Leg = {
  id: string; venue: string; market?: string | null; side: string; status: string;
  opened_at: string | null; initial_cash_usd: string | null; initial_margin_usd: string | null;
  target_notional_usd: string | null; actual_leverage: string | null;
  configured_leverage_limit: string | null; position_quantity?: string | null;
  entry_reference_price?: string | null; entry_mark: string | null; entry_vwap: string | null;
  entry_cost_reference_price?: string | null; entry_reference_notional_usd?: string | null;
  entry_execution_cost_usd?: string | null; entry_execution_cost_bp?: string | null;
  entry_trading_fee_usd?: string | null; entry_total_cost_usd?: string | null;
  entry_quote_time?: string | null; entry_data_status?: "VALID" | "LEGACY_METHODOLOGY" | "NOT_TESTED";
  entry_calculation_version?: string | null; entry_reference_price_source?: string | null;
  entry_cost_na_reason?: string | null;
  legacy_entry_audit?: {
    event_id: string; event_timestamp_utc: string | null; position_quantity: string | null;
    reference_price: string | null; execution_price: string | null;
    signed_price_deviation_usd: string | null; signed_price_deviation_bp: string | null;
    signed_cashflow_usd: string | null; calculation_version: string;
    methodology_status: "LEGACY_METHODOLOGY"; metric_semantics: "HISTORICAL_SIGNED_PRICE_DEVIATION";
    na_reason: "SAME_SNAPSHOT_REFERENCE_QUOTE_UNAVAILABLE";
  } | null;
  current_funding_rate?: string | null; funding_period?: number | null;
  current_funding_cashflow_direction?: "PAY" | "RECEIVE" | "BALANCED" | "UNKNOWN";
  current_funding_cashflow_usd?: string | null; current_funding_cost_usd?: string | null;
  cumulative_funding_cost_usd: string | null; cumulative_entry_slippage_usd?: string | null;
  cumulative_trading_fee_usd?: string | null; cumulative_execution_cost_usd: string | null;
  total_cost_usd: string | null; simulated_equity_usd?: string | null;
  total_cost_status?: "VALID" | "PARTIAL"; total_cost_na_reason?: string | null;
  hypothetical_negative_equity?: boolean; evidence_status: string;
};

type SeriesPoint = {
  leg_id: string; timestamp: string; cumulative_cost_usd?: string;
  cumulative_funding_cost_usd?: string; simulated_equity_usd?: string;
};

type ChartTooltipParam = {
  marker?: string; seriesName?: string; value?: number | string | null;
};

type FundingQuoteAnalysis = {
  basis: "RATES" | "POINTS"; unit: string;
  long_signed_cashflow_value: string; short_signed_cashflow_value: string;
  long_cashflow_direction: "PAY" | "RECEIVE" | "BALANCED";
  short_cashflow_direction: "PAY" | "RECEIVE" | "BALANCED";
  derived_reference_carry_value: string; derived_half_spread_value: string;
  derived_round_trip_spread_value: string; derivation_status: string;
  calculation_version: string; source_event_stage: string; trade_date: string; apply_time: string;
};

type VenueCostTotal = {
  venue: string; leg_count: number; sides: string[];
  cumulative_entry_slippage_usd: string | null;
  cumulative_trading_fee_usd: string | null;
  cumulative_funding_cost_usd: string | null;
  cumulative_execution_cost_usd: string | null;
  total_cost_usd: string | null;
  completeness: "PASS" | "PARTIAL";
  na_reason: string | null;
  calculation_version: string;
  entry_methodology_status?: "VALID" | "LEGACY_METHODOLOGY" | "PARTIAL";
};

const LEGACY_ENTRY_TOOLTIP_ZH = "历史旧口径，缺少同快照基准报价，无法按现行方法可靠重算。";
const LEGACY_ENTRY_TOOLTIP_EN = "Legacy methodology: the same-snapshot reference quote is unavailable, so this entry cannot be reliably restated under the current method.";

export type LongHoldExperimentRecord = {
  id: string; asset: string; variational_market?: string | null; tradexyz_market?: string | null; status: string;
  phase?: "PRESTART_CAPTURE" | "VALIDATED_EXPERIMENT"; opened_at: string | null;
  experiment_na_reason: string | null; notice: string; sample_size: number;
  conclusion_allowed: boolean; comparison_allowed?: boolean; readiness_observed_at?: string;
  series_deferred?: boolean;
  gates?: Record<string, boolean>; legs?: Leg[]; series?: SeriesPoint[];
  venue_cost_totals?: VenueCostTotal[];
  variational_funding_quote_analysis?: FundingQuoteAnalysis | null;
  evidence?: {
    status_evaluated_at_utc?: string | null; status_evaluated_at_et?: string | null;
    variational_market_status?: string; variational_status_reason?: string;
    variational_quote_time?: string | null; variational_quote_age_seconds?: number | null;
    tradexyz_market_status?: string; tradexyz_context_retrieved_at?: string | null;
    entry_window_ready?: boolean; entry_execution_evidence?: string;
    l2_time?: string | null; source_time_difference_seconds?: number | null;
    observation_pipeline_last_success_at?: string | null;
    variational_funding_sync_schedule?: string | null;
    variational_funding_next_sync_at?: string | null;
    variational_funding_source?: string;
    variational_funding_source_error?: string | null;
    variational_funding_event?: {
      long_rate?: string; short_rate?: string; long_points?: string; short_points?: string; basis?: string;
      trade_date?: string; apply_time?: string;
    } | null;
    variational_funding_event_stage?: "UPCOMING" | "LATEST_APPLIED" | null;
    variational_funding_rate_unit?: string;
    variational_funding_observation?: {
      source_url?: string; observed_at?: string; rate_status?: string;
      long_rate_percent?: string; short_rate_percent?: string;
      long_direction?: string; short_direction?: string; interval_label?: string;
    } | null;
  };
};

export type LongHoldPayload = { data: { items: LongHoldExperimentRecord[] }; meta?: Record<string, unknown> };
export type LongHoldDetailPayload = { data: LongHoldExperimentRecord };
type LongHoldSeriesPayload = { data: SeriesPoint[] };
type TimedCacheEntry<T> = { value: T; fetchedAt: number };

const DETAIL_CACHE_TTL_MS = 60_000;
const SERIES_CACHE_TTL_MS = 5 * 60_000;
const DIRECTORY_REFRESH_MS = 5 * 60_000;
const CLIENT_CACHE_MAX_ASSETS = 8;

function readCache<T>(cache: Map<string, TimedCacheEntry<T>>, key: string) {
  const entry = cache.get(key);
  if (!entry) return null;
  cache.delete(key);
  cache.set(key, entry);
  return entry;
}

function writeCache<T>(cache: Map<string, TimedCacheEntry<T>>, key: string, value: T) {
  cache.delete(key);
  cache.set(key, { value, fetchedAt: Date.now() });
  while (cache.size > CLIENT_CACHE_MAX_ASSETS) {
    const oldest = cache.keys().next().value as string | undefined;
    if (oldest == null) break;
    cache.delete(oldest);
  }
}

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");
const GATE_LABELS: Record<string, [string, string]> = {
  schedule_verified: ["官方交易时段", "Official trading schedule"],
  mapping_verified: ["TradeXYZ 映射", "TradeXYZ mapping"],
  variational_funding_available: ["Variational 融资源", "Variational financing source"],
  variational_funding_settlement_verified: ["已结算融资事件证据", "Applied financing-event evidence"],
  variational_funding_direction_verified: ["融资方向语义", "Financing direction semantics"],
  tradexyz_fee_verified: ["TradeXYZ 费用配置", "TradeXYZ fee configuration"],
  variational_market_open: ["Variational 标准时段", "Variational standard hours"],
  tradexyz_market_available: ["TradeXYZ 市场数据", "TradeXYZ market data"],
  entry_window_ready: ["当前入场窗口", "Current entry window"],
  variational_1k_quote_available: ["Variational 1K 基准报价", "Variational $1K reference quote"],
  variational_1m_quote_available: ["Variational 1M 报价", "Variational 1M quote"],
  variational_quote_geometry_valid: ["Variational 同快照报价结构", "Variational same-snapshot quote geometry"],
};

const money = (value: string | null | undefined) => value == null ? "N/A" : new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 2 }).format(Number(value));
const stamp = (value: string | null | undefined, empty = "N/A") => value ? `${new Date(value).toISOString().slice(0, 19).replace("T", " ")} UTC` : empty;
const decimal = (value: string | null | undefined) => value == null || !Number.isFinite(Number(value)) ? null : Number(value);
const seriesName = (legId: string) => `${legId.includes("-tradexyz-") ? "TradeXYZ" : "Variational"} · ${legId.endsWith("-long") ? "Long" : "Short"}`;
const chartDirection = (amount: number, locale: "zh" | "en") => amount > 0
  ? (locale === "zh" ? "融资成本 · 实际支付" : "Financing cost · paid")
  : amount < 0
    ? (locale === "zh" ? "融资收入 · 实际收取" : "Financing income · received")
    : (locale === "zh" ? "融资支付与收取平衡" : "Financing cashflow balanced");

function CostValue({ value, kind }: { value: string | null | undefined; kind: "execution" | "funding" | "total" | "fee" }) {
  const { pick } = useLanguage();
  const amount = decimal(value);
  if (amount == null) return <span className="cost-value is-na">N/A</span>;
  const isNegative = amount < 0;
  const label = kind === "execution"
    ? (isNegative ? pick("历史有符号记录", "Historical signed record") : amount > 0 ? pick("执行成本", "Execution cost") : pick("记录值为零", "Recorded value is zero"))
    : kind === "funding"
      ? (isNegative ? pick("实际收取", "Received") : amount > 0 ? pick("实际支付", "Paid") : pick("无融资现金流", "No financing cashflow"))
      : kind === "fee"
        ? (amount > 0 ? pick("手续费", "Trading fee") : pick("无手续费", "No trading fee"))
        : (isNegative ? pick("净成本抵减", "Net cost offset") : amount > 0 ? pick("净成本", "Net cost") : pick("净成本为零", "Zero net cost"));
  return <span className={`cost-value ${isNegative ? "is-benefit" : amount > 0 ? "is-cost" : "is-neutral"}`}><strong>{money(value)}</strong><small>{label}</small></span>;
}

function EntryCostValue({ leg, field }: { leg: Leg; field: "cost" | "bp" | "fee" | "total" }) {
  const { pick } = useLanguage();
  const legacyUnavailable = leg.entry_data_status === "LEGACY_METHODOLOGY" && field !== "fee";
  if (legacyUnavailable) {
    const tooltip = pick(LEGACY_ENTRY_TOOLTIP_ZH, LEGACY_ENTRY_TOOLTIP_EN);
    return <span className="cost-value is-na" title={tooltip} aria-label={`N/A · ${tooltip}`}><strong>N/A</strong><small>LEGACY_METHODOLOGY</small></span>;
  }
  const value = field === "cost"
    ? leg.entry_execution_cost_usd
    : field === "bp"
      ? leg.entry_execution_cost_bp
      : field === "fee"
        ? leg.entry_trading_fee_usd
        : leg.entry_total_cost_usd;
  if (value == null || !Number.isFinite(Number(value))) return <span className="cost-value is-na">N/A</span>;
  const display = field === "bp" ? `${Number(value).toFixed(2)} BP` : money(value);
  const label = field === "cost"
      ? pick("单边执行成本", "One-way execution cost")
      : field === "bp"
        ? pick("相对参考名义价值", "Versus reference notional")
        : field === "fee"
          ? pick("独立手续费", "Separate trading fee")
          : pick("执行成本 + 手续费", "Execution cost + fee");
  return <span className={`cost-value ${Number(value) > 0 ? "is-cost" : "is-neutral"}`}><strong>{display}</strong><small>{label}</small></span>;
}

function LegacyEntryAudit({ leg }: { leg: Leg }) {
  const { pick } = useLanguage();
  const audit = leg.legacy_entry_audit;
  if (!audit) return null;
  return <details className="legacy-entry-audit"><summary>{pick("历史开仓审计记录", "Historical entry audit record")}</summary><dl>
    <div><dt>{pick("原始有符号价格偏离", "Original signed price deviation")}</dt><dd>{money(audit.signed_price_deviation_usd)}<small>{audit.signed_price_deviation_bp == null ? "N/A" : `${Number(audit.signed_price_deviation_bp).toFixed(5)} BP`}</small></dd></div>
    <div><dt>{pick("历史参考价 / 开仓价", "Historical reference / entry price")}</dt><dd>{audit.reference_price ?? "N/A"} / {audit.execution_price ?? "N/A"}</dd></div>
    <div><dt>{pick("事件时间", "Event time")}</dt><dd>{stamp(audit.event_timestamp_utc)}</dd></div>
    <div><dt>{pick("计算版本", "Calculation version")}</dt><dd>{audit.calculation_version}<small>{audit.metric_semantics}</small></dd></div>
  </dl><p>{pick("该数值仅为不可变历史账本中的有符号价格偏离，不代表开仓返佣、用户实际收益或零执行成本。", "This value is only a signed price deviation in the immutable historical ledger. It is not an entry rebate, realized user income, or zero execution cost.")}</p></details>;
}


function FundingQuoteDecomposition({ analysis }: { analysis: FundingQuoteAnalysis }) {
  const { pick } = useLanguage();
  const formatValue = (value: string) => {
    const numeric = Number(value);
    if (!Number.isFinite(numeric)) return "N/A";
    if (analysis.basis === "RATES") return `${Math.abs(numeric * 100).toFixed(4)}% APR`;
    return `${Math.abs(numeric).toFixed(6)} points`;
  };
  const direction = (value: "PAY" | "RECEIVE" | "BALANCED") => value === "PAY"
    ? pick("支付", "Pay")
    : value === "RECEIVE"
      ? pick("收取", "Receive")
      : pick("平衡", "Balanced");
  const carry = Number(analysis.derived_reference_carry_value);
  const halfSpread = Number(analysis.derived_half_spread_value);
  const carryMeaning = carry > 0
    ? pick("Long 支付 / Short 收取", "Long pays / Short receives")
    : carry < 0
      ? pick("Long 收取 / Short 支付", "Long receives / Short pays")
      : pick("方向 carry 平衡", "Directional carry balanced");

  return <section className="funding-decomposition">
    <header>
      <div><small>BILATERAL QUOTE DECOMPOSITION</small><strong>{pick("净融资现金流与隐含价差分离", "Net financing cashflow vs implied spread")}</strong></div>
      <StatusBadge tone="warning">{analysis.derivation_status}</StatusBadge>
    </header>
    <div className="funding-decomposition-grid">
      <article><small>LONG · NET CASHFLOW</small><strong className={analysis.long_cashflow_direction === "PAY" ? "is-cost" : "is-benefit"}>{direction(analysis.long_cashflow_direction)} · {formatValue(analysis.long_signed_cashflow_value)}</strong><span>{pick("持仓最终实际支付/收取方向", "Final cash paid or received by the position")}</span></article>
      <article><small>SHORT · NET CASHFLOW</small><strong className={analysis.short_cashflow_direction === "PAY" ? "is-cost" : "is-benefit"}>{direction(analysis.short_cashflow_direction)} · {formatValue(analysis.short_signed_cashflow_value)}</strong><span>{pick("负成本表示净融资收入，不等于没有价差", "Negative cost is net financing income, not zero spread")}</span></article>
      <article><small>DERIVED REFERENCE CARRY</small><strong>{formatValue(analysis.derived_reference_carry_value)}</strong><span>{carryMeaning}</span></article>
      <article><small>DERIVED HALF-SPREAD · EACH SIDE</small><strong className={halfSpread > 0 ? "is-cost" : halfSpread < 0 ? "is-benefit" : ""}>{halfSpread > 0 ? "+" : halfSpread < 0 ? "−" : ""}{formatValue(analysis.derived_half_spread_value)}</strong><span>{pick("相对双边中间值的每侧隐含成本", "Implied per-side cost versus the two-sided midpoint")}</span></article>
    </div>
    <footer>{pick("中间 carry 与半价差仅由 Long/Short 双边源值数学推导，不是 Variational 公布的 SOFR、手续费或经纪商收入；历史结算现金流不会因此改写。", "Midpoint carry and half-spread are mathematical decompositions of the two directional source values, not an official SOFR, fee or broker revenue figure. Historical settlement cashflows are not rewritten.")} · {analysis.calculation_version}</footer>
  </section>;
}

function PairCostSummary({ totals }: { totals: VenueCostTotal[] }) {
  const { pick } = useLanguage();
  if (totals.length === 0) return null;
  return <section className="pair-cost-summary"><header><div><small>LONG + SHORT · VENUE NET</small><strong>{pick("平台多空合计", "Venue long + short total")}</strong></div><span>{pick("由后端按 Decimal 汇总同平台 Long + Short；任一腿或成本字段缺失时不以零补齐。", "Server-side Decimal aggregation of venue Long + Short; missing legs or cost fields are never replaced with zero.")}</span></header><div>{totals.map((total) => {
    const legacy = total.na_reason === "LEGACY_ENTRY_COST_NOT_COMPARABLE";
    return <article key={total.venue}><h3>{total.venue}</h3><dl><div><dt>{pick("多空单边执行成本合计", "Long + short one-way execution cost")}</dt><dd><CostValue value={total.cumulative_entry_slippage_usd} kind="execution" /></dd></div><div><dt>{pick("手续费合计", "Total trading fees")}</dt><dd><CostValue value={total.cumulative_trading_fee_usd} kind="fee" /></dd></div><div><dt>{pick("融资净成本", "Net financing cost")}</dt><dd><CostValue value={total.cumulative_funding_cost_usd} kind="funding" /></dd></div><div><dt>{pick("累计净成本", "Cumulative net cost")}</dt><dd><CostValue value={total.total_cost_usd} kind="total" /></dd></div></dl><small title={legacy ? pick(LEGACY_ENTRY_TOOLTIP_ZH, LEGACY_ENTRY_TOOLTIP_EN) : undefined}>{total.completeness} · {total.entry_methodology_status ?? "PARTIAL"} · {total.na_reason ?? total.calculation_version}</small></article>;
  })}</div></section>;
}

function CostSeries({ points }: { points: SeriesPoint[] }) {
  const { locale, pick } = useLanguage();
  const ref = useRef<HTMLDivElement>(null);
  const model = useMemo(() => {
    const grouped = new Map<string, SeriesPoint[]>();
    for (const point of points) grouped.set(point.leg_id, [...(grouped.get(point.leg_id) ?? []), point]);
    const timestamps = [...new Set(points.map((point) => point.timestamp))].sort();
    return { grouped, timestamps };
  }, [points]);
  useEffect(() => {
    if (!ref.current || points.length === 0) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    const { grouped, timestamps } = model;
    chart.setOption({
      animationDuration: 350,
      backgroundColor: "transparent",
      grid: { left: 18, right: 24, top: 34, bottom: 34, containLabel: true },
      tooltip: {
        trigger: "axis",
        backgroundColor: "#1a1e26",
        borderColor: "#343b49",
        textStyle: { color: "#eceef4" },
        formatter: (raw: unknown) => {
          const items = (Array.isArray(raw) ? raw : [raw]) as ChartTooltipParam[];
          return items.map((item) => {
            const value = item.value == null ? NaN : Number(item.value);
            const formatted = Number.isFinite(value)
              ? `${value > 0 ? "+" : value < 0 ? "−" : ""}$${Math.abs(value).toLocaleString("en-US", { maximumFractionDigits: 2 })}`
              : "N/A";
            return `${item.marker ?? ""}${item.seriesName ?? pick("持仓", "Position")}<br/><strong>${formatted}</strong> · ${Number.isFinite(value) ? chartDirection(value, locale) : pick("数据不足", "Insufficient data")}`;
          }).join("<br/>");
        },
      },
      legend: { top: 2, textStyle: { color: "#89a0aa", fontSize: 10 } },
      xAxis: { type: "category", data: timestamps.map((value) => value.slice(5, 16).replace("T", " ")), axisLabel: { color: "#6f8792" }, axisLine: { lineStyle: { color: "#343b49" } } },
      yAxis: {
        type: "value",
        name: pick("累计融资成本 USD\n＋支付 / −收取", "Cumulative financing cost USD\n+ paid / − received"),
        nameGap: 20,
        nameTextStyle: { color: "#8ba1ab", lineHeight: 16 },
        axisLabel: {
          color: "#6f8792",
          formatter: (value: number) => value > 0 ? `+${value.toLocaleString()}` : value < 0 ? `−${Math.abs(value).toLocaleString()}` : "0",
        },
        splitLine: { lineStyle: { color: "#303540" } },
      },
      series: [...grouped.entries()].map(([legId, rows], seriesIndex) => {
        const byTime = new Map(rows.map((row) => [row.timestamp, row.cumulative_funding_cost_usd]));
        return {
          name: seriesName(legId),
          type: "line",
          showSymbol: false,
          connectNulls: false,
          data: timestamps.map((time) => { const value = byTime.get(time); return value == null ? null : Number(value); }),
          markLine: seriesIndex === 0 ? {
            silent: true,
            symbol: "none",
            lineStyle: { color: "#516b77", width: 1.2 },
            label: { show: true, formatter: pick("0 · 支付 / 收取分界", "0 · paid / received boundary"), position: "insideEndTop", color: "#89a0aa", fontSize: 9 },
            data: [{ yAxis: 0 }],
          } : undefined,
        };
      }),
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [locale, model, pick, points.length]);
  return <section className="experiment-cost-figure">
    <header><div><small>FUNDING-ONLY CUMULATIVE COST</small><strong>{pick("四腿累计融资 / 资金费率成本", "Four-leg cumulative financing / funding cost")}</strong></div><div className="cost-direction-guide"><span className="positive">{pick("＋ 正值 · 实际支付融资成本", "+ Positive · financing cost paid")}</span><span className="negative">{pick("− 负值 · 实际收取融资收入", "− Negative · financing income received")}</span></div></header>
    <div className="experiment-cost-chart" ref={ref} aria-label={pick("四腿累计融资成本曲线；正值为支付，负值为收取", "Four-leg cumulative financing-cost chart; positive means paid and negative means received")} />
    <footer>{pick("仅累计已验证的融资/资金费率结算事件并统一换算为 USD；开仓滑点和交易手续费不进入本图，继续在上方持仓卡片中独立展示。", "Only verified financing/funding settlement events are accumulated and converted to USD. Entry slippage and trading fees are excluded from this chart and remain separate in the position cards above.")}</footer>
  </section>;
}

function ExperimentDetailSkeleton({ asset }: { asset: string }) {
  const { pick } = useLanguage();
  return <section className="experiment-detail-loading" aria-busy="true" aria-live="polite">
    <header><strong>{asset}</strong><span>{pick("正在读取该资产的实验详情", "Loading this asset's study detail")}</span></header>
    <div className="experiment-summary">
      {Array.from({ length: 4 }, (_, index) => <div className="component-skeleton-block" key={index}><span className="component-skeleton" /><span className="component-skeleton component-skeleton-value" /><span className="component-skeleton component-skeleton-detail" /></div>)}
    </div>
    <div className="position-grid">
      {Array.from({ length: 4 }, (_, index) => <article className="component-skeleton-block" key={index}><span className="component-skeleton" /><span className="component-skeleton component-skeleton-value" /><span className="component-skeleton component-skeleton-detail" /><span className="component-skeleton component-skeleton-meta" /></article>)}
    </div>
  </section>;
}

export function LongHoldExperiment({
  initialExperiments = [],
  initialDetail = null,
  initialSelected = "",
  initialError = null,
}: {
  initialExperiments?: LongHoldExperimentRecord[];
  initialDetail?: LongHoldExperimentRecord | null;
  initialSelected?: string;
  initialError?: string | null;
}) {
  const { locale, pick } = useLanguage();
  const [experiments, setExperiments] = useState<LongHoldExperimentRecord[]>(initialExperiments);
  const [selected, setSelected] = useState(initialSelected);
  const [detail, setDetail] = useState<LongHoldExperimentRecord | null>(initialDetail);
  const [series, setSeries] = useState<SeriesPoint[]>(initialDetail?.series ?? []);
  const [detailLoading, setDetailLoading] = useState(false);
  const [seriesLoading, setSeriesLoading] = useState(false);
  const [detailUpdatedAt, setDetailUpdatedAt] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(initialError);
  const experimentsRef = useRef(initialExperiments);
  const selectedRef = useRef(initialSelected);
  const detailCacheRef = useRef(new Map<string, TimedCacheEntry<LongHoldExperimentRecord>>(
    initialDetail ? [[initialDetail.id, { value: initialDetail, fetchedAt: 0 }]] : [],
  ));
  const seriesCacheRef = useRef(new Map<string, TimedCacheEntry<SeriesPoint[]>>(
    initialDetail?.series?.length ? [[initialDetail.id, { value: initialDetail.series, fetchedAt: 0 }]] : [],
  ));
  const detailAbortRef = useRef<AbortController | null>(null);
  const seriesAbortRef = useRef<AbortController | null>(null);
  const requestSequenceRef = useRef(0);
  const lastDetailRefreshRef = useRef(0);

  const updateUrl = useCallback((id: string, mode: "push" | "replace" | "none") => {
    if (mode === "none") return;
    const url = new URL(window.location.href);
    url.searchParams.set("asset", id);
    const next = `${url.pathname}?${url.searchParams.toString()}${url.hash}`;
    if (mode === "push") window.history.pushState({ asset: id }, "", next);
    else window.history.replaceState({ asset: id }, "", next);
  }, []);

  const fetchSeries = useCallback(async (id: string, sequence: number, force = false) => {
    const summary = experimentsRef.current.find((item) => item.id === id);
    if (!summary || summary.status !== "ACTIVE") {
      if (selectedRef.current === id) {
        setSeries([]);
        setSeriesLoading(false);
      }
      return;
    }
    const cached = readCache(seriesCacheRef.current, id);
    if (cached && selectedRef.current === id) setSeries(cached.value);
    if (!force && cached && Date.now() - cached.fetchedAt <= SERIES_CACHE_TTL_MS) {
      if (selectedRef.current === id) setSeriesLoading(false);
      return;
    }
    seriesAbortRef.current?.abort();
    const controller = new AbortController();
    seriesAbortRef.current = controller;
    if (selectedRef.current === id) setSeriesLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/v1/experiments/long-hold/${encodeURIComponent(id)}/series?compact=true`, {
        cache: "default",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("series unavailable");
      const body = (await response.json()) as LongHoldSeriesPayload;
      writeCache(seriesCacheRef.current, id, body.data);
      if (sequence === requestSequenceRef.current && selectedRef.current === id) {
        setSeries(body.data);
        setSeriesLoading(false);
        setError(null);
      }
    } catch {
      if (controller.signal.aborted) return;
      if (sequence === requestSequenceRef.current && selectedRef.current === id) {
        setSeriesLoading(false);
        setError("EXPERIMENT_SERIES_REFRESH_FAILED");
      }
    }
  }, []);

  const loadAsset = useCallback(async (id: string, options: { forceDetail?: boolean; forceSeries?: boolean } = {}) => {
    const sequence = ++requestSequenceRef.current;
    detailAbortRef.current?.abort();
    seriesAbortRef.current?.abort();
    const cachedDetail = readCache(detailCacheRef.current, id);
    const cachedSeries = readCache(seriesCacheRef.current, id);
    if (selectedRef.current === id) {
      setDetail(cachedDetail?.value ?? null);
      setSeries(cachedSeries?.value ?? []);
      setDetailUpdatedAt(cachedDetail?.fetchedAt ?? null);
      setDetailLoading(!cachedDetail);
      setSeriesLoading(false);
      setError(null);
    }
    const detailIsFresh = Boolean(cachedDetail && Date.now() - cachedDetail.fetchedAt <= DETAIL_CACHE_TTL_MS);
    void fetchSeries(id, sequence, options.forceSeries ?? false);
    if (!options.forceDetail && detailIsFresh) return;

    const controller = new AbortController();
    detailAbortRef.current = controller;
    if (selectedRef.current === id) setDetailLoading(true);
    try {
      const response = await fetch(`${API_BASE}/api/v1/experiments/long-hold/${encodeURIComponent(id)}?include_series=false`, {
        cache: "default",
        signal: controller.signal,
      });
      if (!response.ok) throw new Error("detail unavailable");
      const body = (await response.json()) as LongHoldDetailPayload;
      if (body.data.id !== id) throw new Error("detail asset mismatch");
      writeCache(detailCacheRef.current, id, body.data);
      lastDetailRefreshRef.current = Date.now();
      if (sequence === requestSequenceRef.current && selectedRef.current === id) {
        setDetail(body.data);
        setDetailUpdatedAt(Date.now());
        setDetailLoading(false);
        setError(null);
      }
    } catch {
      if (controller.signal.aborted) return;
      if (sequence === requestSequenceRef.current && selectedRef.current === id) {
        setDetailLoading(false);
        setError("EXPERIMENT_API_UNAVAILABLE_OR_REFRESH_FAILED");
      }
    }
  }, [fetchSeries]);

  const selectExperiment = useCallback((id: string, historyMode: "push" | "replace" | "none" = "push") => {
    if (!experimentsRef.current.some((item) => item.id === id)) return;
    if (id === selectedRef.current) {
      void loadAsset(id);
      return;
    }
    performance.mark("long-hold-asset-selection-start");
    selectedRef.current = id;
    setSelected(id);
    updateUrl(id, historyMode);
    void loadAsset(id);
  }, [loadAsset, updateUrl]);

  const refreshDirectory = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE}/api/v1/experiments/long-hold?limit=50`, { cache: "default" });
      if (!response.ok) throw new Error("list unavailable");
      const payload = (await response.json()) as LongHoldPayload;
      const items = payload.data.items;
      experimentsRef.current = items;
      setExperiments(items);
      if (!items.some((item) => item.id === selectedRef.current)) {
        const fallback = items.find((item) => item.status === "ACTIVE")?.id ?? items[0]?.id ?? "";
        if (fallback) selectExperiment(fallback, "replace");
      }
    } catch {
      setError("EXPERIMENT_DIRECTORY_REFRESH_FAILED");
    }
  }, [selectExperiment]);

  useEffect(() => {
    experimentsRef.current = experiments;
  }, [experiments]);

  useEffect(() => {
    const frame = window.requestAnimationFrame(() => {
      performance.mark("long-hold-asset-selection-visible");
      try {
        performance.measure("long-hold-asset-selection-feedback", "long-hold-asset-selection-start", "long-hold-asset-selection-visible");
      } catch {
        // Direct SSR loads do not have a selection-start mark.
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [selected]);

  useEffect(() => {
    const urlAsset = new URL(window.location.href).searchParams.get("asset");
    if (initialSelected && urlAsset !== initialSelected) updateUrl(initialSelected, "replace");
    const initialLoad = window.setTimeout(() => {
      if (initialSelected) void loadAsset(initialSelected);
      else void refreshDirectory();
    }, 0);

    const onPopState = () => {
      const requested = new URL(window.location.href).searchParams.get("asset") ?? "";
      const available = experimentsRef.current.some((item) => item.id === requested);
      const fallback = experimentsRef.current.find((item) => item.status === "ACTIVE")?.id ?? experimentsRef.current[0]?.id ?? "";
      if (available) selectExperiment(requested, "none");
      else if (fallback) selectExperiment(fallback, "replace");
    };
    window.addEventListener("popstate", onPopState);
    return () => {
      detailAbortRef.current?.abort();
      seriesAbortRef.current?.abort();
      window.clearTimeout(initialLoad);
      window.removeEventListener("popstate", onPopState);
    };
  }, [initialSelected, loadAsset, refreshDirectory, selectExperiment, updateUrl]);

  useEffect(() => {
    const detailTimer = window.setInterval(() => {
      if (document.visibilityState === "visible" && selectedRef.current) {
        void loadAsset(selectedRef.current, { forceDetail: true });
      }
    }, DETAIL_CACHE_TTL_MS);
    const directoryTimer = window.setInterval(() => {
      if (document.visibilityState === "visible") void refreshDirectory();
    }, DIRECTORY_REFRESH_MS);
    const onVisibility = () => {
      if (document.visibilityState === "visible" && selectedRef.current && Date.now() - lastDetailRefreshRef.current >= DETAIL_CACHE_TTL_MS) {
        void loadAsset(selectedRef.current, { forceDetail: true });
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(detailTimer);
      window.clearInterval(directoryTimer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [loadAsset, refreshDirectory]);

  const directoryCounts = useMemo(() => {
    const active = experiments.filter(item => item.status === "ACTIVE").length;
    const mapping = experiments.filter(item => item.status !== "ACTIVE" && (
      !item.tradexyz_market || item.experiment_na_reason?.includes("MAPPING")
    )).length;
    return { active, mapping, pending: Math.max(0, experiments.length - active - mapping) };
  }, [experiments]);

  const selectedSummary = experiments.find((item) => item.id === selected) ?? null;
  const experiment = detail?.id === selected ? detail : null;
  const selectedAsset = selectedSummary?.asset ?? experiment?.asset ?? "N/A";
  const displayStamp = (value: string | null | undefined, empty?: string) => stamp(value, empty ?? pick("尚未开仓", "Not opened"));
  const isPrestart = experiment?.phase === "PRESTART_CAPTURE";
  const displayedFunding = experiment?.evidence?.variational_funding_observation;
  const apiFunding = experiment?.evidence?.variational_funding_event;
  const appliedBeforeEntry = Boolean(
    apiFunding?.apply_time
      && experiment?.opened_at
      && new Date(apiFunding.apply_time).getTime() <= new Date(experiment.opened_at).getTime()
  );
  const rateLabel = (value?: string) => {
    if (value == null) return "N/A";
    const rate = Number(value);
    if (!Number.isFinite(rate)) return "N/A";
    const direction = rate < 0 ? pick("支付", "Pay") : rate > 0 ? pick("收取", "Receive") : pick("平衡", "Balanced");
    return `${direction} · APR ${Math.abs(rate * 100).toFixed(4)}% · ${pick("日", "daily")} ${Math.abs(rate / 360 * 100).toFixed(4)}%`;
  };
  const pointLabel = (value?: string) => {
    if (value == null) return "N/A";
    const points = Number(value);
    if (!Number.isFinite(points)) return "N/A";
    const direction = points > 0 ? pick("收取", "Receive") : points < 0 ? pick("支付", "Pay") : pick("平衡", "Balanced");
    return `${direction} · ${Math.abs(points).toFixed(6)} points / ${pick("持仓单位", "position unit")}`;
  };

  return <div className="experiment-board">
    <div className="experiment-notice"><strong>SIMULATED EXPERIMENT · {pick("未发生真实交易", "NO REAL TRADES")}</strong><span>{pick("每腿 $1M 现金 / 目标 $1M 敞口 / 实际 1x；四腿使用相同底层数量。负权益后继续记账属于反事实研究规则，不代表真实可执行仓位；真实平台可能强平、追加保证金、限仓、停牌、拒单或改变规则，指示性报价也不等于可执行成交。", "$1M cash / $1M target exposure / actual 1x per leg; all four legs use the same underlying quantity. Accounting below zero equity is a counterfactual research convention, not a live executable position. Real venues may liquidate, demand margin, impose limits, halt markets, reject orders or change rules, and indicative quotes are not executable fills.")}</span></div>
    {error && <div className="market-alert"><strong>{error}</strong><span>{pick("同一资产已有缓存时保留最后成功结果；无缓存时不显示其他资产数据，并在下一周期重试。", "The last successful result is retained when the same asset is cached; otherwise no other asset is substituted, and refresh retries next cycle.")}</span></div>}
    <section className="experiment-directory-overview" aria-label={pick("实验概览", "Study overview")}>
      <div><small>{pick("进行中实验", "ACTIVE STUDIES")}</small><strong>{directoryCounts.active}</strong><span>{pick("已完成四腿原子开仓", "Atomic four-leg entry completed")}</span></div>
      <div><small>{pick("待启动实验", "PENDING STUDIES")}</small><strong>{directoryCounts.pending}</strong><span>{pick("等待一个或多个启动闸门", "Waiting for one or more entry gates")}</span></div>
      <div><small>{pick("对照市场待核实", "MAPPING / COMPARISON GAP")}</small><strong>{directoryCounts.mapping}</strong><span>{pick("无有效 TradeXYZ 映射或仍待核实", "No valid TradeXYZ mapping or still unverified")}</span></div>
    </section>
    <section className="experiment-directory" aria-label={pick("实验目录", "Study directory")}>
      <header><div><small>EXPERIMENT DIRECTORY</small><strong>{pick("选择一个长期对照实验", "Select a long-hold comparison study")}</strong></div><span>{pick("目录状态来自后端权威实验记录；报价出现不代表已经正式开仓。", "Directory status comes from authoritative backend study records; a visible quote does not mean a study has opened.")}</span></header>
      <div>{experiments.map(item => <a
        key={item.id}
        className={item.id === selected ? "is-selected" : ""}
        href={`?asset=${encodeURIComponent(item.id)}`}
        aria-current={item.id === selected ? "true" : undefined}
        onClick={(event) => { event.preventDefault(); selectExperiment(item.id); }}
      >
        <span><strong>{item.asset}</strong><small>{item.variational_market ?? item.asset} ↔ {item.tradexyz_market ?? pick("映射待核实", "mapping pending")}</small></span>
        <StatusBadge tone={item.status === "ACTIVE" ? "good" : "warning"}>{item.status}</StatusBadge>
        <span><small>{pick("正式开仓", "Opened")}</small><b>{displayStamp(item.opened_at)}</b></span>
        <span><small>{pick("有效观察天数", "Complete observation days")}</small><b>{item.sample_size ?? 0}</b></span>
      </a>)}</div>
    </section>
    <div className="experiment-toolbar"><span>{pick("已选择实验", "Selected study")} · <strong>{selectedAsset}</strong>{detailLoading && <small>{pick("详情更新中", "Updating detail")}</small>}{!detailLoading && detailUpdatedAt && <small>{pick("本地快照", "Local snapshot")} · {new Date(detailUpdatedAt).toISOString().slice(11, 19)} UTC</small>}</span>{selectedSummary && selectedSummary.phase !== "PRESTART_CAPTURE" ? <a className="download-link" href={`${API_BASE}/api/v1/experiments/long-hold/${selectedSummary.id}/cost-events.csv`}>{pick("下载成本事件 CSV", "Download cost-event CSV")}</a> : <span className="download-disabled">{pick("正式开仓后提供 CSV", "CSV available after validated entry")}</span>}</div>
    {!selectedSummary ? <div className="empty-state"><strong>{pick("尚未发现可展示的 Swap 对照实验", "No displayable Swap comparison study found")}</strong></div> : !experiment ? detailLoading ? <ExperimentDetailSkeleton asset={selectedAsset} /> : <div className="empty-state experiment-detail-error"><strong>{selectedAsset} · {pick("详情暂时无法读取", "Detail is temporarily unavailable")}</strong><span>{pick("没有使用上一资产的数据替代当前资产。", "Data from the previously selected asset was not used as a substitute.")}</span><button type="button" onClick={() => void loadAsset(selected, { forceDetail: true, forceSeries: true })}>{pick("重试当前资产", "Retry selected asset")}</button></div> : <>
      {experiment.evidence?.variational_funding_source_error && <div className="market-alert"><strong>{pick("融资源暂不可用", "Financing source unavailable")} · {experiment.evidence.variational_funding_source ?? "http"}</strong><span>{experiment.evidence.variational_funding_source_error} · {pick("不使用零值替代。", "Zero is never used as a substitute.")}</span></div>}
      {displayedFunding && <section className="experiment-notice"><strong>BROWSER DISPLAY · {pick("官方页面观察值", "OFFICIAL PAGE OBSERVATION")}</strong><span>Long {displayedFunding.long_rate_percent}% · {displayedFunding.long_direction === "PAY" ? pick("支付", "Pay") : pick("收取", "Receive")} / Short {displayedFunding.short_rate_percent}% · {displayedFunding.short_direction === "PAY" ? pick("支付", "Pay") : pick("收取", "Receive")}</span><span>Daily · {pick("采集", "Observed")} {displayStamp(displayedFunding.observed_at, "N/A")} · {pick("待结算显示值，尚未记入成本账本；周末和节假日调整待核实。", "Preview value pending settlement and not yet recorded in the cost ledger; weekend and holiday adjustments remain subject to verification.")}</span></section>}
      {apiFunding && <section className="experiment-notice"><strong>{pick("VARIATIONAL 已应用融资数据", "VARIATIONAL APPLIED FINANCING DATA")} · {pick("VPS 本地结算", "VPS LOCAL SETTLEMENT")} · {experiment.evidence?.variational_funding_event_stage ?? "UNKNOWN_STAGE"}</strong><span>{apiFunding.basis?.toLowerCase() === "points" ? <>Long {pointLabel(apiFunding.long_points)} / Short {pointLabel(apiFunding.short_points)}</> : <>Long {rateLabel(apiFunding.long_rate)} / Short {rateLabel(apiFunding.short_rate)}</>}</span><span>{apiFunding.trade_date ?? "N/A"} · Apply {displayStamp(apiFunding.apply_time, "N/A")} · {apiFunding.basis ?? "N/A"} · {apiFunding.basis?.toLowerCase() === "points" ? pick("持仓现金流 = 固定持仓数量 × 有符号方向 points；成本 = −现金流", "Position cashflow = fixed quantity × signed directional points; cost = −cashflow") : pick("现金流 = 名义价值 × 有符号年率 ÷ 360", "Cashflow = notional value × signed annual rate ÷ 360")}；{experiment.evidence?.variational_funding_event_stage === "UPCOMING" ? pick("待结算，仅作预览，不计入成本账本", "Pending settlement; preview only and excluded from the cost ledger") : appliedBeforeEntry ? pick("已应用事件早于本实验开仓，不补记成本", "Applied event predates this study entry and is not backfilled") : pick("已应用事件在开仓后按幂等规则入账", "Applied post-entry event is booked idempotently")}；{pick("源值已包含周末/节假日调整，不重复乘数。", "Source values already include weekend/holiday adjustments; no duplicate multiplier is applied.")}</span></section>}
      {experiment.variational_funding_quote_analysis && <FundingQuoteDecomposition analysis={experiment.variational_funding_quote_analysis} />}
      <div className="experiment-summary"><div><small>{pick("实验资产 / 对应市场", "ASSET / PAIR")}</small><strong>{experiment.asset}</strong><span>{experiment.tradexyz_market ?? pick("TradeXYZ 映射待验证", "TradeXYZ mapping pending")}</span></div><div><small>{pick("实验阶段", "EXPERIMENT PHASE")}</small><StatusBadge tone={isPrestart ? "warning" : "good"}>{experiment.phase ?? experiment.status}</StatusBadge><span>{experiment.experiment_na_reason ?? pick("所有启动条件满足", "All entry gates satisfied")}</span></div><div><small>{pick("模拟开仓时间", "SIMULATED OPENED AT")}</small><strong>{displayStamp(experiment.opened_at)}</strong><span>{isPrestart ? `${pick("最近核验", "Last verified")} ${displayStamp(experiment.readiness_observed_at, "N/A")}` : pick("四腿使用同一时间窗原子化建立", "Atomic four-leg same-window entry")}</span></div><div><small>{pick("稳定性样本数", "STABILITY SAMPLE")}</small><strong>{experiment.sample_size ?? 0} OBS</strong><span>{experiment.comparison_allowed ? pick("达到长期比较门槛", "Long-run comparison threshold met") : experiment.conclusion_allowed ? pick("仅可展示初步统计", "Preliminary statistics only") : pick("样本不足，不输出结论", "Insufficient sample; no conclusion")}</span></div></div>
      {isPrestart && experiment.evidence && <section className="experiment-market-state"><div><small>VARIATIONAL</small><StatusBadge tone={experiment.evidence.variational_market_status === "OPEN" ? "good" : "warning"}>{experiment.evidence.variational_market_status ?? "UNKNOWN"}</StatusBadge><span>{experiment.evidence.variational_status_reason ?? "NO_STATUS_EVIDENCE"}</span></div><div><small>TRADEXYZ</small><StatusBadge tone={experiment.evidence.tradexyz_market_status === "AVAILABLE" ? "good" : "warning"}>{experiment.evidence.tradexyz_market_status ?? "UNKNOWN"}</StatusBadge><span>Context {displayStamp(experiment.evidence.tradexyz_context_retrieved_at, "N/A")}</span></div><div><small>STATUS CLOCK</small><strong>{displayStamp(experiment.evidence.status_evaluated_at_utc, "N/A")}</strong><span>ET {experiment.evidence.status_evaluated_at_et?.replace("T", " ") ?? "N/A"}</span></div><div><small>VAR FINANCING SYNC</small><strong>17:05 ET · M–F</strong><span>Next {displayStamp(experiment.evidence.variational_funding_next_sync_at, "N/A")}</span></div><div><small>ENTRY EVIDENCE</small><StatusBadge tone={experiment.evidence.entry_execution_evidence === "PASS" ? "good" : "warning"}>{experiment.evidence.entry_execution_evidence ?? "NOT_TESTED"}</StatusBadge><span>{pick("报价年龄", "Quote age")} {experiment.evidence.variational_quote_age_seconds == null ? "N/A" : `${Math.round(experiment.evidence.variational_quote_age_seconds)}s`} · Δ {experiment.evidence.source_time_difference_seconds == null ? "N/A" : `${Math.round(experiment.evidence.source_time_difference_seconds)}s`}</span></div></section>}
      {isPrestart && experiment.gates && <section className="experiment-gates"><header><strong>{pick("启动闸门", "Entry gates")}</strong><span>{pick("所有项目通过后才会在同一事务创建四腿持仓", "All gates must pass before four positions are created in one transaction")}</span></header><div>{Object.entries(experiment.gates).map(([key, passed]) => <article key={key}><span>{GATE_LABELS[key] ? GATE_LABELS[key][locale === "zh" ? 0 : 1] : key}</span><StatusBadge tone={passed ? "good" : "warning"}>{passed ? "PASS" : "WAITING"}</StatusBadge></article>)}</div></section>}
      {!isPrestart && <PairCostSummary totals={experiment.venue_cost_totals ?? []} />}
      <div className="position-grid">{(experiment.legs ?? []).map((leg) => <article key={leg.id}><header><div><small>{leg.venue}</small><h3>{leg.side}</h3><span>{leg.market ?? experiment.asset}</span></div><StatusBadge tone={leg.status === "ACTIVE" ? "good" : "warning"}>{leg.status}</StatusBadge></header><dl>
        <div><dt>{pick("开仓时间", "Opened at")}</dt><dd>{displayStamp(leg.opened_at)}</dd></div>
        <div><dt>{pick("初始资金 / 保证金", "Initial cash / margin")}</dt><dd>{money(leg.initial_cash_usd)} / {money(leg.initial_margin_usd)}</dd></div>
        <div><dt>{pick("目标敞口 / 固定数量", "Target exposure / fixed quantity")}</dt><dd>{money(leg.target_notional_usd)} / {leg.position_quantity ?? "N/A"}</dd></div>
        <div><dt>{pick("实际杠杆 / 配置上限", "Actual leverage / configured limit")}</dt><dd>{leg.actual_leverage ?? "1"}x / {leg.configured_leverage_limit ?? "2"}x</dd></div>
        <div><dt title={pick("Variational 新方法使用同快照 1K 双边报价中点；TradeXYZ 使用同一 L2 订单簿最优 BID/ASK 中点。旧 Variational 记录仍保留原始参考价并标记旧口径。", "The new Variational method uses the same-snapshot $1K quote midpoint; TradeXYZ uses the same L2 book best BID/ASK midpoint. Legacy Variational records keep their original reference and are labelled accordingly.")}>{pick("参考价格", "Reference price")}</dt><dd>{leg.entry_cost_reference_price ?? leg.entry_reference_price ?? "N/A"}<small className="funding-last-event">{leg.entry_reference_price_source ?? (leg.entry_data_status === "LEGACY_METHODOLOGY" ? "LEGACY_REFERENCE" : "N/A")}</small></dd></div>
        <div><dt>{pick("模拟开仓价格", "Simulated entry price")}</dt><dd>{leg.entry_vwap ?? "N/A"}<small className="funding-last-event">{leg.side === "LONG" ? "ASK / L2 BUY VWAP" : "BID / L2 SELL VWAP"}</small></dd></div>
        <div><dt>{pick("单边执行成本", "One-way execution cost")}</dt><dd><EntryCostValue leg={leg} field="cost" /></dd></div>
        <div><dt>{pick("单边执行成本 BP", "One-way execution cost BP")}</dt><dd><EntryCostValue leg={leg} field="bp" /></dd></div>
        <div><dt>{pick("开仓手续费", "Entry trading fee")}</dt><dd><EntryCostValue leg={leg} field="fee" /></dd></div>
        <div><dt>{pick("开仓总成本", "Total entry cost")}</dt><dd><EntryCostValue leg={leg} field="total" /></dd></div>
        <div><dt>{pick("报价时间", "Quote time")}</dt><dd>{displayStamp(leg.entry_quote_time, "N/A")}</dd></div>
        <div><dt>{pick("数据状态 / 计算版本", "Data status / calculation version")}</dt><dd><StatusBadge tone={leg.entry_data_status === "VALID" ? "good" : "warning"}>{leg.entry_data_status ?? "NOT_TESTED"}</StatusBadge><small className="funding-last-event">{leg.entry_calculation_version ?? "N/A"}</small></dd></div>
        <div><dt>{pick("最近融资事件 / 周期", "Latest financing event / interval")}</dt><dd>{leg.current_funding_cashflow_direction ?? "UNKNOWN"} · {leg.current_funding_rate ?? "N/A"} / {leg.funding_period ? `${leg.funding_period}s` : "N/A"}<small className="funding-last-event">{pick("本期净现金流", "Event net cashflow")} {money(leg.current_funding_cashflow_usd)} · {pick("成本口径", "cost basis")} {money(leg.current_funding_cost_usd)}</small></dd></div>
        <div><dt title={pick("正数表示累计支付，负数表示累计收取。", "Positive means cumulative payments; negative means cumulative receipts.")}>{pick("累计融资净成本", "Cumulative net financing cost")}</dt><dd><CostValue value={leg.cumulative_funding_cost_usd} kind="funding" /></dd></div>
        <div><dt title={leg.total_cost_status === "PARTIAL" ? pick(LEGACY_ENTRY_TOOLTIP_ZH, LEGACY_ENTRY_TOOLTIP_EN) : pick("开仓总成本加融资净成本；正数为净支付，负数为净收入。", "Total entry cost plus net financing cost; positive is net paid and negative is net received.")}>{pick("累计总净成本", "Cumulative total net cost")}</dt><dd><CostValue value={leg.total_cost_usd} kind="total" /></dd></div>
        <div><dt>{pick("模拟权益", "Simulated equity")}</dt><dd>{money(leg.simulated_equity_usd)}</dd></div>
      </dl><LegacyEntryAudit leg={leg} />{leg.hypothetical_negative_equity && <p className="negative-equity">COUNTERFACTUAL_NEGATIVE_EQUITY</p>}<footer>{leg.venue === "Variational" ? "OBSERVED_INDICATIVE" : "L2 SIMULATED FILL"} · {leg.evidence_status} · {leg.entry_data_status ?? "NOT_TESTED"}</footer></article>)}</div>
      <p>{pick("历史曲线按当前有效账本重算；后补或修订事件会更新历史成本，原始估值快照保留供审计。", "History is restated from the current effective ledger. Backfills and corrections update historical costs; recorded valuations remain available for audit.")}</p>
      {series.length > 0 ? <CostSeries points={series} /> : seriesLoading ? <div className="experiment-chart-placeholder is-loading" aria-busy="true"><strong>{pick("融资 / 资金费率长期对比曲线", "Long-run financing / funding cost chart")}</strong><span>{pick("正在按需载入当前资产曲线；其他资产不会在后台重复渲染。", "Loading the selected asset's chart on demand; other assets are not re-rendered in the background.")}</span><span className="component-skeleton component-skeleton-detail" /></div> : <div className="experiment-chart-placeholder"><strong>{pick("融资 / 资金费率长期对比曲线", "Long-run financing / funding cost chart")}</strong><span>{isPrestart ? pick("当前只保存启动条件和源数据证据，不创建虚构历史。", "Only entry conditions and source evidence are stored at this stage; no fabricated history is created.") : pick("等待小时估值和重叠完整日样本形成曲线。", "Waiting for hourly valuations and overlapping complete-day samples.")}</span></div>}
    </>}
  </div>;
}
