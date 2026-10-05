"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { cachedApiFetch } from "@/lib/api-cache";
import type { MarketApiPage } from "./MarketExplorer";
import { useLanguage } from "./Language";
import { useVisiblePolling } from "./useVisiblePolling";
import { DefinedTerm, StatusBadge } from "./UI";

type SwapCostRow = MarketApiPage["data"]["items"][number];

export type SwapCostPayload = {
  data: { items: SwapCostRow[] };
  meta: MarketApiPage["meta"];
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");
const REFRESH_INTERVAL_MS = 30_000;

function utc(value: string | null | undefined) {
  if (!value) return "N/A";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf())
    ? "N/A"
    : `${parsed.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

function number(value: string | null | undefined, currency = false) {
  if (value == null) return "N/A";
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "N/A";
  return new Intl.NumberFormat("en-US", {
    maximumFractionDigits: Math.abs(parsed) >= 1_000 ? 2 : 6,
    ...(currency ? { style: "currency", currency: "USD", notation: "compact" as const } : {}),
  }).format(parsed);
}

function unavailableReason(row: SwapCostRow, pick: (zh: string, en: string) => string) {
  if (row.trading_status === "CLOSED" && row.trading_status_reason === "WEEKEND") {
    return pick("周末闭市", "Weekend closure");
  }
  if (row.trading_status === "CLOSED" && row.trading_status_reason === "DAILY_BREAK") {
    return pick("日内休市", "Daily session break");
  }
  if (row.trading_status === "CLOSED") return pick("当前闭市", "Market closed");
  if (row.trading_status_reason === "UNMAPPED_SWAP_SCHEDULE") {
    return pick("交易时段待官方文档核验", "Schedule pending official-document verification");
  }
  if (row.trading_status === "UNKNOWN") return pick("当前交易状态未知", "Current trading status unknown");
  if (!row.quotes?.size_100k) return pick("官方当前未提供 100K 报价", "No current official $100K quote");
  if (row.freshness !== "FRESH") return pick("报价已陈旧", "Quote is stale");
  if (row.indicative_execution_100k_na_reason === "REFERENCE_UNAVAILABLE") {
    return pick("可靠参考价不可用", "Reliable reference price unavailable");
  }
  if (row.indicative_execution_100k_na_reason === "REFERENCE_TIMESTAMP_UNAVAILABLE") {
    return pick("参考价时间不可用", "Reference timestamp unavailable");
  }
  if (row.indicative_execution_100k_na_reason === "REFERENCE_QUOTE_TIME_SKEW") {
    return pick("参考价与报价时间差过大", "Reference and quote timestamps are too far apart");
  }
  if (row.indicative_execution_100k_na_reason === "INVALID_BID_ASK") {
    return pick("BID / ASK 数据无效", "Invalid BID / ASK data");
  }
  if (!row.indicative_execution_100k) return pick("成本计算证据不完整", "Cost calculation evidence incomplete");
  return pick("当前不可计算", "Not currently calculable");
}

function money(value: string | null | undefined, absolute = false) {
  if (value == null) return "N/A";
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "N/A";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(absolute ? Math.abs(parsed) : parsed);
}

function bp(value: string | null | undefined, absolute = false) {
  if (value == null) return "N/A";
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "N/A";
  return `${new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(absolute ? Math.abs(parsed) : parsed)} BP`;
}

function DirectionalCostCell({
  value,
  format,
  reason,
}: {
  value: string | null | undefined;
  format: "usd" | "bp";
  reason: string;
}) {
  const { pick } = useLanguage();
  if (value == null) return <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>;
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>;
  const payableValue = parsed > 0 ? value : "0";
  const payable = parsed > 0;
  const display = format === "usd" ? money(payableValue) : bp(payableValue);
  return <span className={`swap-cost-impact ${payable ? "swap-cost-impact-cost" : "swap-cost-impact-neutral"}`}>
    <strong>{display}</strong>
    <small>{payable
      ? pick("需要支付的隐含执行成本", "Implied execution cost payable")
      : pick("当前无需支付执行成本", "No execution cost payable")}</small>
  </span>;
}

function RoundTripCell({ row, reason }: { row: SwapCostRow; reason: string }) {
  const { pick } = useLanguage();
  const roundTrip = row.indicative_execution_100k?.round_trip;
  if (!roundTrip) return <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>;
  return <span className="swap-cost-impact swap-cost-impact-neutral">
    <strong>{money(roundTrip.spread_cost_usd)}</strong>
    <small>{bp(roundTrip.spread_cost_bp)} · {pick("完整往返价差", "Full round-trip spread")}</small>
  </span>;
}

function isCalculable(row: SwapCostRow) {
  return Boolean(
    row.trading_status === "OPEN"
      && row.freshness === "FRESH"
      && row.quotes?.size_100k
      && row.indicative_execution_100k,
  );
}

export function SwapCostSimulator({
  initialData = null,
  initialEtag = null,
  initialError = null,
}: {
  initialData?: SwapCostPayload | null;
  initialEtag?: string | null;
  initialError?: string | null;
}) {
  const { pick } = useLanguage();
  const [rows, setRows] = useState<SwapCostRow[]>(initialData?.data.items ?? []);
  const [meta, setMeta] = useState<SwapCostPayload["meta"] | null>(initialData?.meta ?? null);
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(initialData === null);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(initialError);
  const etag = useRef(initialEtag);
  const hasRows = useRef((initialData?.data.items.length ?? 0) > 0);

  const load = useCallback(async (background = false) => {
    if (background) setRefreshing(true);
    else setLoading(true);
    try {
      const headers: HeadersInit = { Accept: "application/json" };
      if (etag.current) headers["If-None-Match"] = etag.current;
      const response = await cachedApiFetch(`${API_BASE}/api/v1/swap-costs`, { headers }, {
        preferCache: !background,
        maxStaleMs: REFRESH_INTERVAL_MS,
      });
      if (response.status === 304) {
        setError(null);
        return;
      }
      if (!response.ok) throw new Error(`API_${response.status}`);
      const body = await response.json() as SwapCostPayload;
      setRows(body.data.items);
      setMeta(body.meta);
      hasRows.current = body.data.items.length > 0;
      etag.current = response.headers.get("ETag");
      setError(null);
    } catch {
      setError(hasRows.current ? "REFRESH_FAILED_SHOWING_LAST_SUCCESS" : "LIVE_DATA_UNAVAILABLE");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useVisiblePolling(() => load(true), initialData !== null, REFRESH_INTERVAL_MS);

  const filteredRows = useMemo(() => {
    const term = search.trim().toLowerCase();
    if (!term) return rows;
    return rows.filter(row => row.symbol.toLowerCase().includes(term) || row.name.toLowerCase().includes(term));
  }, [rows, search]);
  const availableCount = rows.filter(isCalculable).length;
  const unavailableCount = rows.length - availableCount;

  return <>
    <div className="source-strip swap-cost-summary" role="status">
      <div><small>{pick("Swap 合约总数", "TOTAL SWAPS")}</small><strong>{rows.length || meta?.sample_size || "—"}</strong></div>
      <div><small>{pick("当前可计算", "CALCULABLE NOW")}</small><strong>{availableCount}</strong></div>
      <div><small>{pick("当前不可计算", "UNAVAILABLE NOW")}</small><strong>{unavailableCount}</strong></div>
      <div><small>{pick("市场快照获取时间", "SNAPSHOT RETRIEVED")}</small><strong>{utc(meta?.retrieved_at)}</strong></div>
      <div><small>{pick("页面刷新", "PAGE REFRESH")}</small><strong>{refreshing ? "REFRESHING" : "30 SEC"}</strong></div>
    </div>

    <div className="swap-cost-notice">
      <strong>{pick("100K 指示性 RFQ 模拟", "$100K INDICATIVE RFQ SIMULATION")}</strong>
      <p>{pick(
        "本页模拟在 Variational Swap 市场建立 100,000 USD 名义仓位需要支付的方向性执行成本。做多按 100K ASK 吃单，做空按 100K BID 吃单，并相对于同一全市场快照中的 Variational mark 计算报价偏移，以 USD 与 BP 分别展示。页面只展示需要支付的成本，最低显示为 0。若参考价不可用、报价陈旧、市场闭市或两者时间差超过 600 秒，则方向成本显示 N/A。报价仅用于指示性研究，不代表保证成交价格。页面每 30 秒读取本站数据库，不按资产重复请求上游。",
        "This page simulates the directional execution cost payable when opening a USD 100,000 notional position in Variational Swap markets. Long takes the $100K ASK and Short takes the $100K BID, each measured against the Variational mark from the same full-market snapshot and shown in USD and BP. The page shows cost payable only, floored at zero. Directional cost is N/A when reference data is unavailable, the quote is stale, the market is closed, or timestamp skew exceeds 600 seconds. Quotes are indicative research inputs, not guaranteed fills. The page reads the perpdex.io database every 30 seconds without per-asset upstream requests.",
      )}</p>
      <p>{pick(
        "往返完整价差表示按当前 ASK 建仓后立即按 BID 反向成交的理论报价损失，与单边开仓成本不是同一指标。",
        "The full round-trip spread is the theoretical quote loss from entering at ASK and immediately reversing at BID; it is not the same metric as one-way entry cost.",
      )}</p>
    </div>

    {error && <div className="market-alert"><strong>{error}</strong><span>{rows.length
      ? pick("保留最近一次成功结果；30 秒后自动重试。", "Showing the last successful result; retrying in 30 seconds.")
      : pick("当前没有可安全展示的市场快照。", "No safe market snapshot is currently available.")}</span></div>}

    <div className="filter-bar market-filter">
      <label className="search-field">{pick("搜索", "Search")}<input value={search} onChange={event => setSearch(event.target.value)} placeholder={pick("Swap 代码 / 名称", "Swap ticker / name")} /></label>
      <span className="filter-count">{loading ? pick("正在连接…", "Connecting…") : `${filteredRows.length} / ${rows.length}`}</span>
    </div>

    {loading && rows.length === 0 ? <div className="market-loading"><span className="signal signal-info" /><strong>{pick("正在读取全部 Swap 指示性报价", "Reading all Swap indicative quotes")}</strong></div>
      : filteredRows.length === 0 ? <div className="market-loading"><strong>NO_SWAP_MATCH</strong><small>{pick("没有符合搜索条件的 Swap", "No Swap matches the search")}</small></div>
        : <div className="table-scroll"><table className="market-table swap-cost-table"><thead><tr>
          <th>{pick("Swap 资产", "Swap Asset")}</th>
          <th>{pick("市场状态", "Market Status")}</th>
          <th><DefinedTerm definition={{ zh: "Variational 官方全市场快照中的 mark，用于计算方向报价相对偏移；不是保证成交价，也不是 BID/ASK 中间价。", en: "Variational mark from the official full-market snapshot, used to measure directional quote deviation. It is neither a guaranteed fill nor the BID/ASK midpoint." }}>{pick("参考价", "Reference")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "Variational 对 10 万美元规模公开的双边指示性 RFQ。买入吃 ASK，反向卖出吃 BID；不是公开订单簿报价。", en: "Variational's public two-sided indicative RFQ for USD 100,000. A buy takes ASK and the reverse sale takes BID; this is not a public order-book quote." }}>{pick("100K BID / ASK", "$100K BID / ASK")}</DefinedTerm></th>
          <th className="swap-long"><DefinedTerm definition={{ zh: "100,000 ÷ 参考价得到模拟数量；做多成本 = 模拟数量 ×（ASK − 参考价）。", en: "Simulated quantity = 100,000 / reference; Long cost = quantity × (ASK − reference)." }}>{pick("做多 100K 成本", "LONG $100K Cost")}</DefinedTerm></th>
          <th className="swap-long"><DefinedTerm definition={{ zh: "做多成本 USD ÷ 100,000 × 10,000。页面只显示需要支付的正向成本，最低为 0 BP。", en: "Long cost USD / 100,000 × 10,000. The page shows payable positive cost only, with a floor of 0 BP." }}>{pick("做多成本 BP", "LONG Cost BP")}</DefinedTerm></th>
          <th className="swap-short"><DefinedTerm definition={{ zh: "100,000 ÷ 参考价得到模拟数量；做空成本 = 模拟数量 ×（参考价 − BID）。", en: "Simulated quantity = 100,000 / reference; Short cost = quantity × (reference − BID)." }}>{pick("做空 100K 成本", "SHORT $100K Cost")}</DefinedTerm></th>
          <th className="swap-short"><DefinedTerm definition={{ zh: "做空成本 USD ÷ 100,000 × 10,000。页面只显示需要支付的正向成本，最低为 0 BP。", en: "Short cost USD / 100,000 × 10,000. The page shows payable positive cost only, with a floor of 0 BP." }}>{pick("做空成本 BP", "SHORT Cost BP")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "按参考价对应的固定数量，以 ASK 建仓并立即按 BID 反向成交的理论完整价差损失；不等于单边开仓成本。", en: "The theoretical full spread loss from entering at ASK and immediately reversing at BID for the fixed reference-price quantity; not a one-way entry cost." }}>{pick("往返完整价差", "Round-trip Spread")}</DefinedTerm></th>
          <th>{pick("报价时间 / 证据", "Quote Time / Evidence")}</th>
        </tr></thead><tbody>{filteredRows.map(row => {
          const ready = isCalculable(row);
          const quote = row.quotes?.size_100k;
          const metrics = ready ? row.indicative_execution_100k : null;
          const reason = unavailableReason(row, pick);
          const statusTone = row.trading_status === "OPEN" ? "good" : row.trading_status === "CLOSED" ? "critical" : "warning";
          return <tr key={row.id}>
            <td><strong>{row.symbol}</strong><small>{row.name}</small></td>
            <td><StatusBadge tone={statusTone}>{row.trading_status}</StatusBadge><small>{row.trading_status_reason}</small></td>
            <td className="mono"><strong>{number(row.reference_price)}</strong><small>{row.reference_price_source ?? "REFERENCE_UNAVAILABLE"}</small></td>
            <td className="mono quote-pair">{quote ? <><span><i>BID</i> {number(quote.bid)}</span><span><i>ASK</i> {number(quote.ask)}</span></> : <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>}</td>
            <td className="swap-long"><DirectionalCostCell value={metrics?.long_entry.execution_cost_usd} format="usd" reason={reason} /></td>
            <td className="swap-long"><DirectionalCostCell value={metrics?.long_entry.execution_cost_bp} format="bp" reason={reason} /></td>
            <td className="swap-short"><DirectionalCostCell value={metrics?.short_entry.execution_cost_usd} format="usd" reason={reason} /></td>
            <td className="swap-short"><DirectionalCostCell value={metrics?.short_entry.execution_cost_bp} format="bp" reason={reason} /></td>
            <td><RoundTripCell row={row} reason={reason} /></td>
            <td><StatusBadge tone={ready ? "good" : "warning"}>{ready ? "OBSERVED_INDICATIVE" : row.indicative_execution_100k_na_reason ?? row.freshness}</StatusBadge><small>{pick("报价", "Quote")} {utc(row.quote_updated_at)}</small><small>{pick("参考价", "Reference")} {utc(row.reference_timestamp)}</small>{metrics?.reference_quote_time_skew_seconds && <small>Δt {metrics.reference_quote_time_skew_seconds}s</small>}<small>{row.classification_status}</small></td>
          </tr>;
        })}</tbody></table></div>}
  </>;
}
