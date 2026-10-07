"use client";

import { useCallback, useMemo, useRef, useState } from "react";
import { cachedApiFetch } from "@/lib/api-cache";
import type { MarketApiPage } from "./MarketExplorer";
import { useLanguage } from "./Language";
import { useVisiblePolling } from "./useVisiblePolling";
import { ComponentSkeleton, DefinedTerm, StatusBadge } from "./UI";
import { dataFreshness, utcTimestamp } from "@/lib/data-freshness";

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
  if (!row.quotes?.size_1k || !row.quotes?.size_100k) {
    return pick("官方当前未同时提供 1K 与 100K 报价", "No current paired $1K and $100K quote");
  }
  if (row.freshness !== "FRESH") return pick("报价已陈旧", "Quote is stale");
  if (row.indicative_execution_100k_na_reason === "INVALID_QUOTE_GEOMETRY") {
    return pick("同快照报价结构异常", "Invalid same-snapshot quote geometry");
  }
  if (row.indicative_execution_100k_na_reason === "QUOTE_TIMESTAMP_UNAVAILABLE") {
    return pick("报价时间不可用", "Quote timestamp unavailable");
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
  if (!Number.isFinite(parsed) || parsed < 0) {
    return <span className="swap-cost-na"><strong>N/A</strong><small>{pick("同快照报价结构异常", "Invalid same-snapshot quote geometry")}</small></span>;
  }
  const display = format === "usd" ? money(value) : bp(value);
  return <span className="swap-cost-impact swap-cost-impact-cost">
    <strong>{display}</strong>
    <small>{pick("预计执行成本", "Estimated execution cost")}</small>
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
      && row.quotes?.size_1k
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
  const snapshotFreshness = dataFreshness(meta, 5 * 60_000);

  return <>
    <div className="source-strip swap-cost-summary" role="status">
      <div><small>{pick("Swap 合约总数", "TOTAL SWAPS")}</small><strong>{rows.length || meta?.sample_size || "—"}</strong></div>
      <div><small>{pick("当前可计算", "CALCULABLE NOW")}</small><strong>{availableCount}</strong></div>
      <div><small>{pick("当前不可计算", "UNAVAILABLE NOW")}</small><strong>{unavailableCount}</strong></div>
      <div><small>LAST_UPDATED_AT</small><strong>{utcTimestamp(snapshotFreshness.lastUpdatedAt)}</strong></div>
      <div><small>{pick("新鲜度", "FRESHNESS")}</small><strong>{snapshotFreshness.status}</strong></div>
      <div><small>{pick("页面刷新", "PAGE REFRESH")}</small><strong>{refreshing ? "REFRESHING" : "30 SEC"}</strong></div>
    </div>

    <div className="swap-cost-notice">
      <strong>{pick("100K 模拟执行成本", "$100K ESTIMATED EXECUTION COST")}</strong>
      <p>{pick(
        "本页使用 Variational 同一 quotes.updated_at 报价快照中的 1K RFQ 与 100K RFQ，模拟建立 100,000 USD 名义 Long / Short 仓位时的预计执行成本。Long 对比 100K ASK，Short 对比 100K BID，并以同快照 1K BID / ASK 中点作为小额报价基准。结果以 USD 与 BP 表示，仅作为当前同快照 RFQ 报价偏离的预计执行成本，不代表保证成交价格。页面每 30 秒读取本站数据库，不按资产重复请求上游。",
        "This page uses the $1K and $100K RFQs from the same Variational quotes.updated_at snapshot to estimate the execution cost of establishing a USD 100,000 Long or Short position. Long is compared with the $100K ASK, Short with the $100K BID, using the same-snapshot $1K BID / ASK midpoint as the small-quote reference. Results are shown in USD and BP solely as Estimated Execution Cost based on current same-snapshot RFQ quote deviation; they are not guaranteed fill prices. The page reads the perpdex.io database every 30 seconds without per-asset upstream requests.",
      )}</p>
      <p>{pick(
        "100K 即时往返价差与单边开仓成本属于不同指标，不混合计算。报价缺失、陈旧、闭市或同快照报价结构异常时显示 N/A，不使用旧值或归零。",
        "The $100K immediate round-trip spread and one-way entry cost are separate metrics and are not mixed. Missing, stale, closed-market or invalid same-snapshot quotes display N/A without stale-value substitution or zero flooring.",
      )}</p>
      <p>{pick(
        "名称严格以 “Swap on ” 开头的新资产会随统一市场快照自动加入。交易时段或报价证据尚未完成核验时，资产仍保留在列表中，预计执行成本显示 N/A。",
        "New assets whose names strictly begin with “Swap on ” are added automatically from the shared market snapshot. While trading-hours or quote evidence remains unverified, the asset stays visible and Estimated Execution Cost is shown as N/A.",
      )}</p>
    </div>

    {error && <div className="market-alert"><strong>{error}</strong><span>{rows.length
      ? pick("保留最近一次成功结果；30 秒后自动重试。", "Showing the last successful result; retrying in 30 seconds.")
      : pick("当前没有可安全展示的市场快照。", "No safe market snapshot is currently available.")}</span></div>}

    <div className="filter-bar market-filter">
      <label className="search-field">{pick("搜索", "Search")}<input value={search} onChange={event => setSearch(event.target.value)} placeholder={pick("Swap 代码 / 名称", "Swap ticker / name")} /></label>
      <span className="filter-count">{loading ? pick("正在连接…", "Connecting…") : `${filteredRows.length} / ${rows.length}`}</span>
    </div>

    {loading && rows.length === 0 ? <ComponentSkeleton label={pick("正在读取已保存的 Swap 指示性报价", "Reading saved Swap indicative quotes")} rows={6} />
      : filteredRows.length === 0 ? <div className="market-loading"><strong>NO_SWAP_MATCH</strong><small>{pick("没有符合搜索条件的 Swap", "No Swap matches the search")}</small></div>
        : <div className="table-scroll"><table className="market-table swap-cost-table"><thead><tr>
          <th>{pick("Swap 资产", "Swap Asset")}</th>
          <th>{pick("市场状态", "Market Status")}</th>
          <th><DefinedTerm definition={{ zh: "Variational 对 10 万美元规模公开的双边指示性 RFQ；下方同时列出同一 quotes.updated_at 下的 1K 报价中点作为计算基准。", en: "Variational's public two-sided indicative RFQ for USD 100,000; the same quotes.updated_at $1K quote midpoint is shown below as the calculation reference." }}>{pick("100K BID / ASK", "$100K BID / ASK")}</DefinedTerm></th>
          <th className="swap-long"><DefinedTerm definition={{ zh: "Long 使用 100K ASK；预计成本 = 100,000 ×（100K ASK ÷ 同快照 1K 中点 − 1）。", en: "Long uses the $100K ASK; estimated cost = 100,000 × ($100K ASK / same-snapshot $1K midpoint − 1)." }}>{pick("LONG $100K 预计成本", "LONG $100K Estimated Cost")}</DefinedTerm></th>
          <th className="swap-long"><DefinedTerm definition={{ zh: "LONG 预计成本 USD ÷ 100,000 × 10,000。", en: "LONG estimated cost USD / 100,000 × 10,000." }}>{pick("LONG 成本 BP", "LONG Cost BP")}</DefinedTerm></th>
          <th className="swap-short"><DefinedTerm definition={{ zh: "Short 使用 100K BID；预计成本 = 100,000 ×（1 − 100K BID ÷ 同快照 1K 中点）。", en: "Short uses the $100K BID; estimated cost = 100,000 × (1 − $100K BID / same-snapshot $1K midpoint)." }}>{pick("SHORT $100K 预计成本", "SHORT $100K Estimated Cost")}</DefinedTerm></th>
          <th className="swap-short"><DefinedTerm definition={{ zh: "SHORT 预计成本 USD ÷ 100,000 × 10,000。", en: "SHORT estimated cost USD / 100,000 × 10,000." }}>{pick("SHORT 成本 BP", "SHORT Cost BP")}</DefinedTerm></th>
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
            <td className="mono quote-pair">{quote ? <><span><i>BID</i> {number(quote.bid)}</span><span><i>ASK</i> {number(quote.ask)}</span>{metrics && <small>{pick("同快照 1K 中点", "Same-snapshot $1K midpoint")} {number(metrics.quote_reference_mid)}</small>}</> : <span className="swap-cost-na"><strong>N/A</strong><small>{reason}</small></span>}</td>
            <td className="swap-long"><DirectionalCostCell value={metrics?.long_entry.execution_cost_usd} format="usd" reason={reason} /></td>
            <td className="swap-long"><DirectionalCostCell value={metrics?.long_entry.execution_cost_bp} format="bp" reason={reason} /></td>
            <td className="swap-short"><DirectionalCostCell value={metrics?.short_entry.execution_cost_usd} format="usd" reason={reason} /></td>
            <td className="swap-short"><DirectionalCostCell value={metrics?.short_entry.execution_cost_bp} format="bp" reason={reason} /></td>
            <td><RoundTripCell row={row} reason={reason} /></td>
            <td><StatusBadge tone={ready ? "good" : "warning"}>{ready ? "OBSERVED_INDICATIVE" : row.indicative_execution_100k_na_reason ?? row.freshness}</StatusBadge><small>{metrics?.quality_status ?? "NOT_TESTED"} · {pick("同快照报价", "Same-snapshot quote")} {utc(row.quote_updated_at)}</small>{metrics && <small>{metrics.calculation_version}</small>}<small>{row.classification_status}</small></td>
          </tr>;
        })}</tbody></table></div>}
  </>;
}
