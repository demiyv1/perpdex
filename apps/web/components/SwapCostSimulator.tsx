"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { cachedApiFetch } from "@/lib/api-cache";
import type { MarketApiPage } from "./MarketExplorer";
import { useLanguage } from "./Language";
import { useVisiblePolling } from "./useVisiblePolling";
import { DefinedTerm, StatusBadge } from "./UI";

type SwapCostRow = MarketApiPage["data"]["items"][number];
type BuyTakerCost = NonNullable<SwapCostRow["indicative_execution_100k"]>["buy_taker"];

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

function bp(value: string | null | undefined) {
  if (value == null) return "N/A";
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return "N/A";
  return `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 2 }).format(parsed)} BP`;
}

function BuyCostCell({
  cost,
  reason,
}: {
  cost: BuyTakerCost | null;
  reason: string;
}) {
  const { pick } = useLanguage();
  if (!cost) return <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>;
  return <span className="swap-cost-impact swap-cost-impact-cost">
    <strong>{number(cost.spread_cost_usd, true)}</strong>
    <small>{pick("价差成本 · 非额外手续费", "Spread cost · not an additional fee")}</small>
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
        "Variational 只向用户提供可接受的双边 RFQ，成本模拟统一按吃单处理。买入 100K 使用 ASK，成本按相同数量立即以 BID 反向成交产生的价差损失计算；折合 BP = 美元价差成本 ÷ 100,000 × 10,000。交易手续费按 0 记录。该报价是指示性报价，不是保证成交回报。页面每 30 秒读取本站数据库，不按资产重复请求上游。",
        "Variational presents users with two-sided RFQs to accept, so every cost simulation uses taker execution. A USD 100K buy consumes ASK; cost is the spread loss from immediately reversing the same quantity at BID. Equivalent BP = USD spread cost / 100,000 × 10,000. Trading fee is recorded as zero. The quote is indicative, not a guaranteed fill. The page reads the perpdex.io database every 30 seconds without per-asset upstream requests.",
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
          <th><DefinedTerm definition={{ zh: "Variational 对 10 万美元规模公开的双边指示性 RFQ。买入吃 ASK，反向卖出吃 BID；不是公开订单簿报价。", en: "Variational's public two-sided indicative RFQ for USD 100,000. A buy takes ASK and the reverse sale takes BID; this is not a public order-book quote." }}>{pick("100K BID / ASK", "$100K BID / ASK")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "买入 100K 时接受 ASK 的指示性成交价格。", en: "Indicative execution price when accepting ASK for a USD 100K buy." }}>{pick("100K 买入吃单价", "$100K Buy Taker Price")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "按 ASK 买入 100K 后，以相同数量按 BID 立即反向成交产生的美元价差损失。它不是额外手续费。", en: "USD spread loss from buying USD 100K at ASK and immediately reversing the same quantity at BID. It is not an additional fee." }}>{pick("买入价差成本", "Buy Spread Cost")}</DefinedTerm></th>
          <th><DefinedTerm definition={{ zh: "美元价差成本 ÷ 100,000 × 10,000。只显示需要支付的非负成本 BP。", en: "USD spread cost / 100,000 × 10,000. Only the non-negative BP cost paid is shown." }}>{pick("折合点差成本（BP）", "Equivalent Spread Cost (BP)")}</DefinedTerm></th>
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
            <td className="mono quote-pair">{quote ? <><span><i>BID</i> {number(quote.bid)}</span><span><i>ASK</i> {number(quote.ask)}</span></> : <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>}</td>
            <td className="mono">{metrics ? number(metrics.buy_taker.execution_price) : "N/A"}</td>
            <td><BuyCostCell cost={metrics?.buy_taker ?? null} reason={reason} /></td>
            <td className="mono">{metrics ? bp(metrics.buy_taker.spread_cost_bp) : "N/A"}</td>
            <td><StatusBadge tone={ready ? "good" : "warning"}>{ready ? "OBSERVED_INDICATIVE" : row.freshness}</StatusBadge><small>{utc(row.quote_updated_at)}</small><small>{row.classification_status}</small></td>
          </tr>;
        })}</tbody></table></div>}
  </>;
}
