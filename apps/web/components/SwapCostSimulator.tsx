"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { cachedApiFetch } from "@/lib/api-cache";
import type { MarketApiPage } from "./MarketExplorer";
import { useLanguage } from "./Language";
import { useVisiblePolling } from "./useVisiblePolling";
import { DefinedTerm, StatusBadge } from "./UI";

type SwapCostRow = MarketApiPage["data"]["items"][number];
type QuoteImpact = NonNullable<SwapCostRow["indicative_execution_100k"]>["long_entry"];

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
  if (!row.indicative_execution_100k) return pick("成本计算证据不完整", "Cost calculation evidence incomplete");
  return pick("当前不可计算", "Not currently calculable");
}

function impactLabel(impact: QuoteImpact, pick: (zh: string, en: string) => string) {
  if (impact.kind === "COST") return pick("成本", "Cost");
  if (impact.kind === "IMPROVEMENT") return pick("价格改善", "Price improvement");
  return pick("无价格偏差", "No price deviation");
}

function ImpactCell({
  impact,
  reason,
}: {
  impact: QuoteImpact | null;
  reason: string;
}) {
  const { pick } = useLanguage();
  if (!impact) return <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>;
  return <span className={`swap-cost-impact swap-cost-impact-${impact.kind.toLowerCase()}`}>
    <strong>{impactLabel(impact, pick)} {number(impact.amount_usd, true)}</strong>
    <small>{number(impact.bps)} bps</small>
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
        "Variational 不公开订单簿。本表使用统一市场快照中的 10 万美元 BID / ASK 指示性 RFQ，与同一快照的 Mark 比较；它不是保证成交价。页面每 30 秒读取本站数据库，统一上游市场快照仍按既定分钟任务采集，不按资产重复请求。",
        "Variational does not publish an order book. This table compares the $100K indicative RFQ BID / ASK in the shared market snapshot with the same snapshot's Mark; it is not a guaranteed fill. The page reads the perpdex.io database every 30 seconds, while the canonical upstream market snapshot remains the shared minute job with no per-asset requests.",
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
          <th><DefinedTerm definition={{ zh: "平台用于估值的参考价格，不是保证成交价。", en: "Platform reference price used for valuation; not a guaranteed execution price." }}>{pick("Mark 参考价", "Mark Reference")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "官方公开的 10 万美元规模指示性 RFQ 卖出价和买入价，不是公开订单簿报价。", en: "Public indicative RFQ bid and ask for USD 100,000, not public order-book quotes." }}>{pick("100K 卖出 / 买入报价", "$100K Sell / Buy Quote")}</DefinedTerm></th>
          <th>{pick("模拟买入成本 / 改善", "Simulated Buy Cost / Improvement")}</th>
          <th>{pick("模拟卖出成本 / 改善", "Simulated Sell Cost / Improvement")}</th>
          <th><DefinedTerm definition={{ zh: "同一数量按 ASK 买入后立即按 BID 卖出的指示性价差；Variational 交易手续费按 0 计算。", en: "Indicative spread from buying at ASK and immediately selling the same quantity at BID; Variational trading fee is treated as zero." }}>{pick("即时往返成本", "Immediate Round-trip Cost")}</DefinedTerm></th>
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
            <td className="mono">{number(row.mark_price)}</td>
            <td className="mono quote-pair">{quote ? <><span><i>BID</i> {number(quote.bid)}</span><span><i>ASK</i> {number(quote.ask)}</span></> : <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>}</td>
            <td><ImpactCell impact={metrics?.long_entry ?? null} reason={reason} /></td>
            <td><ImpactCell impact={metrics?.short_entry ?? null} reason={reason} /></td>
            <td><ImpactCell impact={metrics?.immediate_round_trip ?? null} reason={reason} /></td>
            <td><StatusBadge tone={ready ? "good" : "warning"}>{ready ? "OBSERVED_INDICATIVE" : row.freshness}</StatusBadge><small>{utc(row.quote_updated_at)}</small><small>{row.classification_status}</small></td>
          </tr>;
        })}</tbody></table></div>}
  </>;
}
