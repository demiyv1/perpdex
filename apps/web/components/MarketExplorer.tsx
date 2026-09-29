"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import { useCallback, useEffect, useRef, useState } from "react";
import Decimal from "decimal.js";
import { StatusBadge } from "./UI";
import { useLanguage } from "./Language";
import { cachedApiFetch } from "@/lib/api-cache";
import { useVisiblePolling } from "./useVisiblePolling";

export type MarketView = "assets" | "swaps";
type Sort = "symbol" | "gross_oi" | "long_oi" | "short_oi" | "net_oi" | "volume_24h" | "netting";
type NetDirection = "LONG" | "SHORT" | "BALANCED" | "UNKNOWN";
type TradingStatus = "OPEN" | "CLOSED" | "UNKNOWN" | "NOT_APPLICABLE";

type PageMeta = {
  as_of: string | null;
  retrieved_at: string;
  schema_fingerprint?: string;
  validation_status: string;
  sample_size: number;
  data_mode: string;
  cache_status?: string;
  upstream_rate_limit_count?: number;
  upstream_request_count?: number;
  notice: string;
};

type MarketRow = {
  id: string;
  symbol: string;
  name: string;
  platform?: string;
  market_count?: number;
  instrument_type: string;
  classification_basis?: string;
  classification_status: string;
  mark_price: string | null;
  long_open_interest: string | null;
  short_open_interest: string | null;
  gross_open_interest: string | null;
  user_net_exposure: string | null;
  net_open_interest_signed: string | null;
  net_open_interest_abs: string | null;
  net_open_interest_direction: NetDirection;
  net_open_interest_ratio: string | null;
  natural_netting_ratio: string | null;
  volume_24h: string | null;
  mapping_status?: string;
  raw_funding_rate?: string | null;
  funding_interval_seconds?: number;
  funding_direction_model?: string;
  rate_type: "PERP_FUNDING" | "SWAP_FINANCING";
  raw_rate: string | null;
  long_rate: string | null;
  short_rate: string | null;
  long_rate_direction: "PAY" | "RECEIVE" | "BALANCED" | "UNKNOWN";
  short_rate_direction: "PAY" | "RECEIVE" | "BALANCED" | "UNKNOWN";
  rate_unit: string | null;
  rate_period_seconds: number | null;
  rate_period_label: string | null;
  rate_event_stage: string;
  rate_source_timestamp: string | null;
  rate_retrieved_at: string | null;
  rate_validation_status: "PASS" | "FAIL" | "PARTIAL" | "NOT_TESTED";
  rate_na_reason: string | null;
  rate_source: string;
  rate_settlement_verified: boolean;
  rate_sign_convention: string;
  base_spread_bps?: string | null;
  quotes?: {
    size_1k: Quote | null;
    size_100k: Quote | null;
    size_1m: Quote | null;
  };
  quote_updated_at?: string | null;
  freshness: string;
  updated_at?: string | null;
  oi_updated_at?: string | null;
  na_reason: string | null;
  trading_status: TradingStatus;
  trading_status_reason: string;
  trading_status_basis: string;
  trading_status_as_of: string;
  trading_schedule: string | null;
  trading_timezone: string | null;
  trading_schedule_source_url: string | null;
  trading_schedule_verified_at: string | null;
  trading_schedule_match_basis: string | null;
  trading_schedule_document_hash: string | null;
  experiment_id?: string | null;
  experiment_status?: string;
  experiment_opened_at?: string | null;
  experiment_na_reason?: string | null;
};

type Quote = { bid: string; ask: string };
type QuoteImpactKind = "COST" | "IMPROVEMENT" | "NEUTRAL";
type QuoteImpact = { kind: QuoteImpactKind; amountUsd: string; bps: string };

const REFERENCE_NOTIONAL = new Decimal("100000");

function directionalQuoteImpact(
  markValue: string | null | undefined,
  quoteValue: string | null | undefined,
  side: "LONG" | "SHORT",
): QuoteImpact | null {
  if (!markValue || !quoteValue) return null;
  try {
    const mark = new Decimal(markValue);
    const quote = new Decimal(quoteValue);
    if (!mark.isPositive() || !quote.isPositive()) return null;
    const adversePriceDelta = side === "LONG" ? quote.minus(mark) : mark.minus(quote);
    const amountUsd = adversePriceDelta.mul(REFERENCE_NOTIONAL.div(quote));
    const bps = adversePriceDelta.div(mark).mul(10_000);
    const kind: QuoteImpactKind = amountUsd.isPositive()
      ? "COST"
      : amountUsd.isNegative()
        ? "IMPROVEMENT"
        : "NEUTRAL";
    return { kind, amountUsd: amountUsd.abs().toString(), bps: bps.abs().toString() };
  } catch {
    return null;
  }
}

function roundTripQuoteCost(
  markValue: string | null | undefined,
  bidValue: string | null | undefined,
  askValue: string | null | undefined,
): QuoteImpact | null {
  if (!markValue || !bidValue || !askValue) return null;
  try {
    const mark = new Decimal(markValue);
    const bid = new Decimal(bidValue);
    const ask = new Decimal(askValue);
    if (!mark.isPositive() || !bid.isPositive() || !ask.isPositive() || ask.lt(bid)) return null;
    const spread = ask.minus(bid);
    const amountUsd = spread.mul(REFERENCE_NOTIONAL.div(ask));
    const bps = spread.div(mark).mul(10_000);
    return {
      kind: amountUsd.isZero() ? "NEUTRAL" : "COST",
      amountUsd: amountUsd.toString(),
      bps: bps.toString(),
    };
  } catch {
    return null;
  }
}

function QuoteImpactMetric({
  impact,
  naReason,
}: {
  impact: QuoteImpact | null;
  naReason: string;
}) {
  const { pick } = useLanguage();
  if (!impact) return <><strong>N/A</strong><span>{naReason}</span></>;
  const label = impact.kind === "COST"
    ? pick("预估成本", "Estimated cost")
    : impact.kind === "IMPROVEMENT"
      ? pick("价格改善", "Price improvement")
      : pick("无价格偏差", "No price deviation");
  const bpsLabel = impact.kind === "COST"
    ? pick("不利滑点", "adverse slippage")
    : impact.kind === "IMPROVEMENT"
      ? pick("有利偏差", "favorable deviation")
      : pick("无偏差", "no deviation");
  return <>
    <strong className={`quote-impact-${impact.kind.toLowerCase()}`}>{label} {compactNumber(impact.amountUsd, true)}</strong>
    <span>{compactNumber(impact.bps)} bps · {bpsLabel}</span>
  </>;
}

export type MarketApiPage = {
  data: {
    items: MarketRow[];
    page: { limit: number; next_cursor: string | null; has_more: boolean };
  };
  meta: PageMeta;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");
const PAGE_SIZE = 50;

function compactNumber(value: string | null, currency = false) {
  if (value === null) return "N/A";
  const number = Number(value);
  if (!Number.isFinite(number)) return "N/A";
  return new Intl.NumberFormat("en-US", {
    notation: Math.abs(number) >= 1000 ? "compact" : "standard",
    maximumFractionDigits: Math.abs(number) >= 1000 ? 2 : 4,
    ...(currency ? { style: "currency", currency: "USD" } : {}),
  }).format(number);
}

function percent(value: string | null, scale = 100) {
  if (value === null) return "N/A";
  const number = Number(value);
  return Number.isFinite(number) ? `${(number * scale).toFixed(4)}%` : "N/A";
}

function signedCurrency(value: string | null) {
  if (value === null) return "N/A";
  const number = Number(value);
  if (!Number.isFinite(number)) return "N/A";
  const magnitude = compactNumber(String(Math.abs(number)), true);
  return number > 0 ? `+${magnitude}` : number < 0 ? `−${magnitude}` : magnitude;
}

function holdingRateValue(value: string | null, unit: string | null) {
  if (value === null) return "N/A";
  const number = Number(value);
  if (!Number.isFinite(number)) return "N/A";
  if (unit?.includes("ANNUAL") && unit.includes("DECIMAL")) return `${(number * 100).toFixed(4)}% p.a.`;
  if (unit?.includes("DECIMAL")) return `${(number * 100).toFixed(4)}%`;
  if (unit?.includes("POINTS")) return `${number.toFixed(6)} pts/unit`;
  return number.toFixed(8);
}

function RateDirection({ direction }: { direction: MarketRow["long_rate_direction"] }) {
  const { pick } = useLanguage();
  const label = direction === "PAY"
    ? pick("支付", "PAY")
    : direction === "RECEIVE"
      ? pick("收取", "RECEIVE")
      : direction === "BALANCED"
        ? pick("平衡", "BALANCED")
        : pick("未知", "UNKNOWN");
  return <span className={`rate-direction rate-${direction.toLowerCase()}`}>{label}</span>;
}

function HoldingRateCell({ row, compact = false }: { row: MarketRow; compact?: boolean }) {
  const { pick } = useLanguage();
  if (row.rate_type === "PERP_FUNDING") {
    return <div className="holding-rate-cell">
      <small className="rate-kind">PERP FUNDING</small>
      <b>{holdingRateValue(row.raw_rate, row.rate_unit)}</b>
      <small>{row.rate_period_label ?? pick("周期未知", "Unknown period")} · {pick("当前周期原始值，方向待验证", "Raw current-period value, direction unverified")}</small>
      {!compact && <small>AS OF {utc(row.rate_source_timestamp)} · {row.rate_validation_status}</small>}
    </div>;
  }
  if (row.long_rate === null || row.short_rate === null) {
    return <div className="holding-rate-cell">
      <small className="rate-kind">SWAP FINANCING</small>
      <b>N/A</b>
      <small>{row.rate_na_reason ?? "SWAP_FINANCING_CAPTURE_UNAVAILABLE"}</small>
    </div>;
  }
  return <div className="holding-rate-cell swap-rate-cell">
    <small className="rate-kind">SWAP FINANCING · {row.rate_event_stage}</small>
    <span><i>LONG</i><b>{holdingRateValue(row.long_rate, row.rate_unit)}</b><RateDirection direction={row.long_rate_direction} /></span>
    <span><i>SHORT</i><b>{holdingRateValue(row.short_rate, row.rate_unit)}</b><RateDirection direction={row.short_rate_direction} /></span>
    <small>{row.rate_period_label ?? "N/A"} · {row.rate_validation_status} · AS OF {utc(row.rate_source_timestamp)}</small>
    {!compact && row.rate_na_reason && <small>{row.rate_na_reason}</small>}
  </div>;
}

function utc(value: string | null | undefined) {
  if (!value) return "N/A";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf())
    ? "N/A"
    : `${parsed.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

function NetExposureCell({ row }: { row: MarketRow }) {
  const { pick } = useLanguage();
  const direction = row.net_open_interest_direction ?? "UNKNOWN";
  if (row.net_open_interest_abs === null || direction === "UNKNOWN") {
    return <span className="na-value">N/A<small>OI_UNAVAILABLE</small></span>;
  }
  const tone = direction === "LONG" ? "good" : direction === "SHORT" ? "critical" : "muted";
  const label = direction === "LONG" ? pick("多头净敞口", "Net Long exposure") : direction === "SHORT" ? pick("空头净敞口", "Net Short exposure") : pick("多空平衡", "Balanced");
  return <div className="net-exposure"><span><StatusBadge tone={tone}>{direction}</StatusBadge><b>{compactNumber(row.net_open_interest_abs, true)}</b></span><small>{label} · SIGNED {signedCurrency(row.net_open_interest_signed)}</small></div>;
}

const tradingReason: Record<string, [string, string]> = {
  STANDARD_HOURS_WITH_FRESH_QUOTE: ["当前可交易时段", "Standard session with fresh quote"],
  WEEKEND: ["周末闭市", "Weekend closure"],
  DAILY_BREAK: ["日内休市", "Daily session break"],
  QUOTE_UNAVAILABLE_DURING_OPEN_WINDOW: ["计划开市，但报价缺失", "Scheduled open, quote unavailable"],
  STALE_QUOTE_DURING_OPEN_WINDOW: ["计划开市，但报价陈旧", "Scheduled open, quote is stale"],
  QUOTE_TIMESTAMP_IN_FUTURE: ["报价时间异常", "Quote timestamp is in the future"],
  INVALID_QUOTE_TIMESTAMP: ["报价时间无效", "Invalid quote timestamp"],
  UNMAPPED_SWAP_SCHEDULE: ["时段未映射", "Swap schedule unmapped"],
};

function TradingStatusCell({ row }: { row: MarketRow }) {
  const { pick } = useLanguage();
  const status = row.trading_status ?? "UNKNOWN";
  const tone = status === "OPEN" ? "good" : status === "CLOSED" ? "critical" : "warning";
  const reason = tradingReason[row.trading_status_reason];
  return <div className="trading-status-cell">
    <span><StatusBadge tone={tone}>{status}</StatusBadge><small>{reason ? pick(reason[0], reason[1]) : row.trading_status_reason}</small></span>
    <small>{row.trading_schedule ?? pick("无已验证标准时段", "No verified standard schedule")}</small>
    <small>{row.trading_timezone ? "ET · America/New_York" : "N/A"} · AS OF {utc(row.trading_status_as_of)}</small>
    {row.trading_schedule_match_basis && <small>{row.trading_schedule_match_basis} · VERIFIED {utc(row.trading_schedule_verified_at)}</small>}
  </div>;
}

export function MarketExplorer({
  view,
  basePath = "/markets",
  initialPage = null,
  initialEtag = null,
  initialError = null,
}: {
  view: MarketView;
  basePath?: string;
  initialPage?: MarketApiPage | null;
  initialEtag?: string | null;
  initialError?: string | null;
}) {
  const { pick } = useLanguage();
  const [rows, setRows] = useState<MarketRow[]>(initialPage?.data.items ?? []);
  const [meta, setMeta] = useState<PageMeta | null>(initialPage?.meta ?? null);
  const [pageInfo, setPageInfo] = useState<MarketApiPage["data"]["page"] | null>(initialPage?.data.page ?? null);
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<Sort>("gross_oi");
  const [order, setOrder] = useState<"asc" | "desc">("desc");
  const [cursor, setCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<(string | null)[]>([]);
  const [loading, setLoading] = useState(initialPage === null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const [selectedSwap, setSelectedSwap] = useState<string>("");
  const initialKey = `${view}:${new URLSearchParams({ platform: "Variational", limit: String(PAGE_SIZE), sort: "gross_oi", order: "desc", ...(view === "swaps" ? { instrument_type: "SWAP" } : {}) }).toString()}`;
  const etag = useRef<{ key: string; value: string } | null>(initialEtag ? { key: initialKey, value: initialEtag } : null);
  const hasRows = useRef((initialPage?.data.items.length ?? 0) > 0);
  const loadedQueryKey = useRef<string | null>(initialPage ? initialKey : null);
  const requestSequence = useRef(0);

  const load = useCallback(async (background = false) => {
    const requestId = ++requestSequence.current;
    const params = new URLSearchParams({
      platform: "Variational",
      limit: String(PAGE_SIZE),
      sort,
      order,
    });
    if (view === "swaps") params.set("instrument_type", "SWAP");
    if (search.trim()) params.set("search", search.trim());
    if (cursor) params.set("cursor", cursor);
    const key = `${view}:${params.toString()}`;
    const headers: HeadersInit = { Accept: "application/json" };
    if (etag.current?.key === key) headers["If-None-Match"] = etag.current.value;
    if (background) setRefreshing(true);
    else setLoading(true);
    try {
      const endpoint = view === "assets" ? "/api/v1/assets" : "/api/v1/markets";
      const response = await cachedApiFetch(`${API_BASE}${endpoint}?${params}`, {
        headers,
      }, { preferCache: !background });
      if (response.status === 304) {
        setError(null);
        return;
      }
      if (!response.ok) throw new Error(`API_${response.status}`);
      const body = await response.json() as MarketApiPage;
      if (requestId !== requestSequence.current) return;
      setRows(body.data.items);
      hasRows.current = body.data.items.length > 0;
      setPageInfo(body.data.page);
      setMeta(body.meta);
      setError(null);
      loadedQueryKey.current = key;
      const responseEtag = response.headers.get("ETag");
      if (responseEtag) etag.current = { key, value: responseEtag };
    } catch {
      if (requestId === requestSequence.current) {
        setError(hasRows.current ? "REFRESH_FAILED_SHOWING_LAST_SUCCESS" : "LIVE_DATA_UNAVAILABLE");
      }
    } finally {
      if (requestId === requestSequence.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [cursor, order, search, sort, view]);

  const currentQueryKey = (() => {
    const params = new URLSearchParams({ platform: "Variational", limit: String(PAGE_SIZE), sort, order });
    if (view === "swaps") params.set("instrument_type", "SWAP");
    if (search.trim()) params.set("search", search.trim());
    if (cursor) params.set("cursor", cursor);
    return `${view}:${params.toString()}`;
  })();

  useEffect(() => {
    if (loadedQueryKey.current === currentQueryKey) return;
    void load(false);
  }, [currentQueryKey, load]);
  // Query changes (including a missing SSR payload) are loaded by the effect
  // above; this hook is only the 60-second visible-page refresh loop.
  useVisiblePolling(() => load(true), true);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setCursor(null);
      setCursorHistory([]);
      etag.current = null;
      setSearch(searchInput);
    }, 400);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  function resetQuery(next: () => void) {
    setCursor(null);
    setCursorHistory([]);
    etag.current = null;
    next();
  }

  const monitored = rows.find(row => row.symbol === selectedSwap) ?? rows[0];
  const reference = monitored?.quotes?.size_100k;
  const quoteReady = Boolean(
    reference
    && monitored?.freshness === "FRESH"
    && monitored?.trading_status === "OPEN",
  );
  const quoteNaReason = !reference
    ? "QUOTE_UNAVAILABLE"
    : monitored?.freshness !== "FRESH"
      ? monitored?.freshness ?? "QUOTE_UNAVAILABLE"
      : monitored?.trading_status !== "OPEN"
        ? `MARKET_${monitored?.trading_status ?? "UNKNOWN"}`
        : "INVALID_QUOTE";
  const longImpact = quoteReady
    ? directionalQuoteImpact(monitored?.mark_price, reference?.ask, "LONG")
    : null;
  const shortImpact = quoteReady
    ? directionalQuoteImpact(monitored?.mark_price, reference?.bid, "SHORT")
    : null;
  const roundTripCost = quoteReady
    ? roundTripQuoteCost(monitored?.mark_price, reference?.bid, reference?.ask)
    : null;

  return <>
    <div className="market-tabs" role="tablist" aria-label={pick("Markets 数据视图", "Markets data view")}>
      <Link role="tab" aria-selected={view === "assets"} className={view === "assets" ? "active" : ""} href={`${basePath}?view=assets`}>
        <span>01</span>{pick("资产聚合", "Asset Aggregate")}
      </Link>
      <Link role="tab" aria-selected={view === "swaps"} className={view === "swaps" ? "active" : ""} href={`${basePath}?view=swaps`}>
        <span>02</span>{pick("Swap 合约明细", "Swap Contracts")}
      </Link>
      <div className="live-source"><span className={`signal ${error ? "signal-warning" : "signal-good"}`} />{pick("VARIATIONAL 官方 API · 60 秒", "VARIATIONAL PUBLIC API · 60S")}</div>
    </div>

    <div className="source-strip" role="status">
      <div><small>{pick("数据模式", "DATA MODE")}</small><strong>{meta?.data_mode === "live" ? "LIVE" : loading ? "CONNECTING" : "UNKNOWN"}</strong></div>
      <div><small>{pick("最近获取", "LAST RETRIEVED")}</small><strong>{utc(meta?.retrieved_at)}</strong></div>
      <div><small>{pick("结构校验", "SCHEMA")}</small><strong>{meta?.validation_status ?? "PENDING"}</strong></div>
      <div><small>{pick("结果数", "RESULTS")}</small><strong>{meta?.sample_size ?? "—"}</strong></div>
      <div><small>{pick("缓存 / 上游", "CACHE / UPSTREAM")}</small><strong>{refreshing ? "REFRESHING" : meta?.cache_status ?? "—"} · {meta?.upstream_request_count ?? 0} REQ · {meta?.upstream_rate_limit_count ?? 0}×429</strong></div>
    </div>

    {error && <div className="market-alert"><strong>{error}</strong><span>{rows.length ? pick("保留最近一次成功结果；下一轮将在 60 秒内自动重试。", "Showing the last successful result; the next automatic retry occurs within 60 seconds.") : pick("当前没有可安全展示的缓存，请确认本站 API 正在运行。", "No safe cached result is available. Confirm that the perpdex.io API is running.")}</span></div>}

    {view === "swaps" && <section className="quote-monitor" aria-label={pick("100K 指示性成交成本监视器", "$100K Indicative Execution Cost Monitor")}>
      <div className="monitor-heading"><div><small>{pick("100K 指示性 RFQ 报价", "$100K INDICATIVE RFQ QUOTE")}</small><h3>{pick("100K 指示性成交成本监视器", "$100K Indicative Execution Cost Monitor")}</h3><p>{pick("Variational 没有公开订单簿；BID / ASK 是 OLP 按 100K 规模提供的公开指示性 RFQ 报价。价格优于 Mark 时显示“价格改善”，不再显示为负成本。", "Variational has no public order book. BID / ASK are public indicative OLP RFQ prices for $100K size. A quote better than Mark is labelled price improvement, never negative cost.")}</p></div><label>Swap<select value={monitored?.symbol ?? ""} onChange={event => setSelectedSwap(event.target.value)}>{rows.map(row => <option key={row.id} value={row.symbol}>{row.symbol} · {row.name}</option>)}</select></label></div>
      <div className="monitor-grid">
        <div><small>{pick("Mark 参考价", "MARK REFERENCE")}</small><strong>{compactNumber(monitored?.mark_price ?? null, true)}</strong><span>{pick("仅作价格影响基准，不是成交价", "Reference only, not an execution price")}</span></div>
        <div><small>{pick("100K 卖出 / 买入报价", "$100K SELL / BUY QUOTE")}</small><strong>{reference ? `${compactNumber(reference.bid)} / ${compactNumber(reference.ask)}` : "N/A"}</strong><span>BID / ASK · {reference ? monitored?.freshness : "QUOTE_UNAVAILABLE"}</span></div>
        <div className="monitor-cost-primary"><small>{pick("即时往返价差", "IMMEDIATE ROUND-TRIP SPREAD")}</small><QuoteImpactMetric impact={roundTripCost} naReason={quoteNaReason} /><span>{pick("同一数量按 ASK 买入、按 BID 卖出；交易手续费为 0", "Buy at ASK and sell the same quantity at BID; trading fee is zero")}</span></div>
        <div><small>{pick("多单开仓价格影响", "LONG ENTRY PRICE IMPACT")}</small><QuoteImpactMetric impact={longImpact} naReason={quoteNaReason} /><span>{pick("买入采用 ASK · 相对 Mark", "Buy uses ASK · versus Mark")}</span></div>
        <div><small>{pick("空单开仓价格影响", "SHORT ENTRY PRICE IMPACT")}</small><QuoteImpactMetric impact={shortImpact} naReason={quoteNaReason} /><span>{pick("卖出采用 BID · 相对 Mark", "Sell uses BID · versus Mark")}</span></div>
        <div><small>{pick("市场状态 / 报价时间", "MARKET / QUOTE TIME")}</small><strong>{monitored?.trading_status ?? "UNKNOWN"}</strong><span>{utc(monitored?.quote_updated_at)}</span></div>
      </div>
    </section>}

    <div className="filter-bar market-filter">
      <label className="search-field">{pick("搜索", "Search")}<input value={searchInput} onChange={event => setSearchInput(event.target.value)} placeholder={pick("代码 / 名称", "Ticker / name")} /></label>
      <label>{pick("排序", "Sort")}<select value={sort} onChange={event => resetQuery(() => setSort(event.target.value as Sort))}><option value="gross_oi">Gross OI</option><option value="long_oi">Long OI</option><option value="short_oi">Short OI</option><option value="net_oi">Net OI</option><option value="volume_24h">24H Volume</option><option value="netting">Netting</option><option value="symbol">Ticker</option></select></label>
      <button className="order-button" onClick={() => resetQuery(() => setOrder(value => value === "desc" ? "asc" : "desc"))} aria-label={pick("切换排序方向", "Toggle sort direction")}>{order === "desc" ? "DESC ↓" : "ASC ↑"}</button>
      <span className="filter-count">{loading ? pick("正在连接…", "Connecting…") : `${rows.length} / ${meta?.sample_size ?? 0}`}</span>
    </div>

    {loading && rows.length === 0 ? <div className="market-loading"><span className="signal signal-info" /><strong>{pick("正在读取 Variational 官方市场数据", "Reading official Variational market data")}</strong><small>{pick("首次连接通常需要数秒", "The first connection may take a few seconds")}</small></div> : rows.length === 0 ? <div className="market-loading"><strong>{view === "swaps" ? "NO_SWAP_NAME_MATCH" : "NO_MARKET_MATCH"}</strong><small>{pick("没有符合当前严格规则和搜索条件的结果", "No results match the current strict rules and search query")}</small></div> : <div className="table-scroll">
      {view === "assets" ? <table className="market-table asset-oi-table"><thead><tr><th>{pick("资产", "Asset")}</th><th>{pick("标记价格", "Mark")}</th><th>{pick("持仓费率（年化明确标注）", "Holding Rate (annualization labeled)")}</th><th>{pick("多头 OI (USDC)", "Long OI (USDC)")}</th><th>{pick("空头 OI (USDC)", "Short OI (USDC)")}</th><th>{pick("总 OI", "Gross OI")}</th><th>{pick("净 OI / 方向", "Net OI / Direction")}</th><th>{pick("净敞口比例", "Net Exposure")}</th><th>{pick("自然净额率", "Netting")}</th><th>{pick("24H 成交额", "24H Volume")}</th><th>{pick("数据新鲜度", "Freshness")}</th></tr></thead><tbody>{rows.map(row => <tr key={row.id}><td><strong>{row.symbol}</strong><small>{row.name} · {row.instrument_type}</small></td><td className="mono">{compactNumber(row.mark_price, true)}</td><td><HoldingRateCell row={row} compact /></td><td className="mono oi-long">{compactNumber(row.long_open_interest, true)}</td><td className="mono oi-short">{compactNumber(row.short_open_interest, true)}</td><td className="mono">{compactNumber(row.gross_open_interest, true)}</td><td><NetExposureCell row={row} /></td><td className="mono">{percent(row.net_open_interest_ratio)}</td><td className="mono">{percent(row.natural_netting_ratio)}</td><td className="mono">{compactNumber(row.volume_24h, true)}</td><td><StatusBadge>{row.freshness}</StatusBadge><small>OI {utc(row.oi_updated_at)}</small></td></tr>)}</tbody></table> : <table className="market-table swap-table"><thead><tr><th>{pick("Swap 合约", "Swap Contract")}</th><th>{pick("市场状态", "Market Status")}</th><th>{pick("标记价格", "Mark")}</th><th>{pick("融资费率 Long / Short（p.a. / 非年化点数）", "Financing Long / Short (p.a. / non-annualized points)")}</th><th>{pick("多头 OI (USDC)", "Long OI (USDC)")}</th><th>{pick("空头 OI (USDC)", "Short OI (USDC)")}</th><th>{pick("总 OI", "Gross OI")}</th><th>{pick("净 OI / 方向", "Net OI / Direction")}</th><th>{pick("净敞口比例", "Net Exposure")}</th><th>{pick("自然净额率", "Netting")}</th><th>{pick("报价时间", "Quote Time")}</th><th>{pick("长期成本对照", "Long-Hold Study")}</th><th>{pick("验证状态", "Validation")}</th></tr></thead><tbody>{rows.map(row => <tr key={row.id}><td><strong>{row.symbol}</strong><small>{row.name}</small></td><td><TradingStatusCell row={row} /></td><td className="mono">{compactNumber(row.mark_price, true)}</td><td><HoldingRateCell row={row} /></td><td className="mono oi-long">{compactNumber(row.long_open_interest, true)}</td><td className="mono oi-short">{compactNumber(row.short_open_interest, true)}</td><td className="mono">{compactNumber(row.gross_open_interest, true)}</td><td><NetExposureCell row={row} /></td><td className="mono">{percent(row.net_open_interest_ratio)}</td><td className="mono">{percent(row.natural_netting_ratio)}</td><td className="mono">{utc(row.quote_updated_at)}<small>{row.freshness}</small></td><td><StatusBadge tone="warning">{row.experiment_status ?? "WAITING"}</StatusBadge><small>{row.experiment_opened_at ? `OPEN ${utc(row.experiment_opened_at)}` : row.experiment_na_reason ?? "NOT_STARTED"}</small></td><td><StatusBadge>{row.classification_status}</StatusBadge><small>{row.classification_basis}</small></td></tr>)}</tbody></table>}
    </div>}

    <div className="pagination-bar">
      <button disabled={cursorHistory.length === 0 || loading} onClick={() => { const history = [...cursorHistory]; const previous = history.pop() ?? null; setCursorHistory(history); setCursor(previous); etag.current = null; }}>← {pick("上一页", "Previous")}</button>
      <span>{pick(`每页 ${PAGE_SIZE} 条 · 游标分页`, `${PAGE_SIZE} per page · cursor pagination`)}</span>
      <button disabled={loading || !pageInfo?.has_more || !pageInfo.next_cursor} onClick={() => {
        setCursorHistory(history => [...history, cursor]);
        setCursor(pageInfo?.next_cursor ?? null);
        etag.current = null;
      }}>{pick("下一页", "Next")} →</button>
    </div>
  </>;
}
