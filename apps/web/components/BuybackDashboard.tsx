"use client";

import Decimal from "decimal.js";
import { useEffect, useState } from "react";
import { useLanguage } from "./Language";
import styles from "./BuybackDashboard.module.css";

type Summary = {
  purchase_count?: number; quantities_by_token?: Record<string, string>;
  payments_by_asset?: Record<string, string>; warnings?: string[];
};
type Day = {
  day_utc: string; run_id: string | null; coverage: string; summary: Summary | null;
  captured_at: string | null; last_attempt_status: string; last_attempt_at: string | null;
  using_previous_capture: boolean;
};
type Execution = {
  id: string; occurred_at: string; quantity: string; payment_quantity: string;
  execution_index: string; execution_price: string | null; fee_quantity: string | null;
  fee_asset: string | null; provider_trade_id: string | null; provider_hash: string | null;
  provider_hash_status: "AVAILABLE" | "ZERO_HASH_FROM_PROVIDER" | "NOT_PROVIDED";
  raw_fill_sha256: string; raw_evidence_status: "AVAILABLE" | "PRUNED";
  raw_fill: { px?: string; fee?: string; feeToken?: string; hash?: string } | null;
};
type EventPage = { items: Execution[]; next_offset: number | null; total: number; run_id: string };
const apiBase = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
const HYPE = "hypercore:0x0d01dc56dcaaca66ad901c959b4011ec";
const USDC = "hypercore:0x6d1e7cde53ba9467b783cb7c530ce054";
const number = (value: string | undefined, places = 2) => value == null ? "—" : new Decimal(value).toFixed(places).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
const stamp = (value: string | null) => value ? `${value.replace("T", " ").slice(0, 19)} UTC` : "—";

export function BuybackDashboard() {
  const { pick } = useLanguage();
  const [days, setDays] = useState(90);
  const [series, setSeries] = useState<Day[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<EventPage | null>(null);
  const [error, setError] = useState("");
  const [eventError, setEventError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [eventLoading, setEventLoading] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(`${apiBase}/api/v1/buybacks?days=${days}`, { signal: controller.signal, cache: "no-store" })
      .then(async response => {
        if (!response.ok) throw new Error(response.status === 503 ? "UNAVAILABLE" : "FETCH_FAILED");
        return response.json();
      }).then(payload => {
        const rows: Day[] = payload.data.series;
        setSeries(rows);
        setSelected(current => rows.some(row => row.day_utc === current) ? current : [...rows].reverse().find(row => row.run_id)?.day_utc ?? rows.at(-1)?.day_utc ?? null);
        setError(""); setLoading(false);
      }).catch(reason => {
        if (!controller.signal.aborted) { setError(reason.message); setLoading(false); }
      });
    return () => controller.abort();
  }, [days]);

  const day = series.find(row => row.day_utc === selected);
  const runId = day?.run_id;
  useEffect(() => {
    if (!runId) return;
    const controller = new AbortController();
    fetch(`${apiBase}/api/v1/buybacks/runs/${runId}?offset=${offset}&limit=50`, { signal: controller.signal, cache: "no-store" })
      .then(async response => { if (!response.ok) throw new Error("FETCH_FAILED"); return response.json(); })
      .then(payload => { setPage(payload.data); setEventError(false); setEventLoading(false); })
      .catch(() => { if (!controller.signal.aborted) { setEventError(true); setEventLoading(false); } });
    return () => controller.abort();
  }, [runId, offset]);

  const choose = (row: Day) => {
    setSelected(row.day_utc); setOffset(0); setPage(null); setEventError(false); setEventLoading(!!row.run_id);
  };
  const coverage = (row: Day | undefined) => row?.coverage === "COMPLETE" ? pick("接口覆盖完整", "API coverage complete") : row?.coverage === "PARTIAL" ? pick("部分覆盖", "Partial coverage") : pick("尚无覆盖证明", "Coverage unknown");
  const quantity = day?.summary?.quantities_by_token?.[HYPE] ?? (day?.coverage === "COMPLETE" && day.summary?.purchase_count === 0 ? "0" : undefined);
  const payment = day?.summary?.payments_by_asset?.[USDC] ?? (day?.coverage === "COMPLETE" && day.summary?.purchase_count === 0 ? "0" : undefined);
  const peak = Math.max(1, ...series.map(row => Number(row.summary?.payments_by_asset?.[USDC] ?? 0)));
  const displayed = page?.run_id === runId ? page : null;

  return <div className={styles.root}>
    <header className={styles.heading}>
      <div><span className={styles.eyebrow}>VALUE CAPTURE / 01</span><h1>{pick("回购，回到每一笔成交。", "Buybacks, traced to each fill.")}</h1><p>{pick("从实际买入开始，观察平台价值如何回流。按日记录，逐笔可查。", "Follow actual purchases to see where value flows. Daily records, with execution evidence.")}</p></div>
      <span className={styles.daily}>{pick("计划更新时点", "PLANNED CADENCE")}<b>00:10 UTC</b></span>
    </header>

    <div className={styles.toolbar}>
      <div><span className={styles.dot} /> <strong>Hyperliquid</strong><span>Assistance Fund · HYPE / USDC</span></div>
      <div><label>{pick("时间范围", "Range")} <select aria-label={pick("时间范围", "Range")} value={days} onChange={event => { setDays(Number(event.target.value)); setLoading(true); setOffset(0); }}><option value={7}>7 {pick("天", "days")}</option><option value={30}>30 {pick("天", "days")}</option><option value={90}>90 {pick("天", "days")}</option></select></label></div>
    </div>
    {error && <div role="alert" className={styles.warning}>{error === "UNAVAILABLE" ? pick("回购模块尚未启用，或数据服务暂不可用。", "The buyback module is disabled or temporarily unavailable.") : pick("读取失败。已加载的数据保留在下方，等待下一次自动读取。", "Loading failed. Previously loaded data is retained until the next automatic read.")}</div>}
    {loading && <p role="status">{pick("正在读取已保存的成交…", "Loading recorded executions…")}</p>}
    {!loading && !error && !series.some(row => row.run_id) && <div className={styles.warning}>{pick("尚未采集到可展示的日期。未知日期不会显示为零。", "No captured dates yet. Unknown days are not represented as zero.")}</div>}

    <div className={styles.selection}><h2>{selected ?? "—"} <small>UTC</small></h2><span className={day?.coverage === "COMPLETE" ? styles.good : styles.muted}>{coverage(day)}</span></div>
    {day?.using_previous_capture && <div role="alert" className={styles.warning}>{pick("最近一次采集失败或覆盖不足；以下保留之前较完整的采集结果。", "Latest capture failed or has reduced coverage; an earlier, more complete capture is retained below.")} {stamp(day.last_attempt_at)}</div>}
    {day?.last_attempt_status === "FAILED" && !day.using_previous_capture && <div role="alert" className={styles.warning}>{pick("该日期采集失败，尚无可用结果。", "Capture failed for this date; no saved result is available.")}</div>}
    {day?.summary?.warnings?.includes("UNSUPPORTED_ASSISTANCE_FUND_MARKET") && <p className={styles.warning}>{pick("该日存在尚未适配的成交市场；这里只展示已识别的 HYPE/USDC 买入小计。", "An unsupported market was observed on this date. Only recognized HYPE/USDC purchases are shown.")}</p>}
    {day?.summary?.warnings?.includes("RECENT_10000_FILL_WINDOW_NOT_PROVEN") && <p className={styles.warning}>{pick("未能证明接口历史窗口覆盖整日；数据可能被最近 10,000 笔限制截断。", "The retained API history could not be shown to cover the full day; the 10,000-fill limit may truncate it.")}</p>}
    <div className={styles.metrics}>
      <article><label>{pick("已观测买入量", "Observed purchases")}</label><strong>{number(quantity)} <small>HYPE</small></strong><p>{pick("实际成交数量，未扣代币手续费", "Gross executed quantity before token fees")}</p></article>
      <article><label>{pick("已观测成交支出", "Observed consideration")}</label><strong>{number(payment)} <small>USDC</small></strong><p>{pick("成交价 × 数量，不含手续费", "Execution price × size, excluding fees")}</p></article>
      <article><label>{pick("可追溯成交", "Traceable executions")}</label><strong>{day?.summary?.purchase_count?.toLocaleString() ?? "—"}</strong><p>{pick("采集于", "Captured")} {stamp(day?.captured_at ?? null)}</p></article>
    </div>

    <section className={styles.panel} aria-label={pick("每日成交支出", "Daily consideration")}>
      <div className={styles.sectionHead}><h2>{pick("每日买入轨迹", "Daily purchase trail")}</h2><span>{pick("USDC · 点击日期查看明细", "USDC · select a day for details")}</span></div>
      <div className={styles.timeline}>
        {series.map(row => { const value = row.summary?.payments_by_asset?.[USDC]; return <button key={row.day_utc} aria-pressed={row.day_utc === selected} aria-label={`${row.day_utc} · ${value ?? pick("未知", "Unknown")} USDC · ${coverage(row)}`} className={row.day_utc === selected ? styles.activeDay : ""} onClick={() => choose(row)}>
          <span className={styles.barTrack}>{value != null ? <i style={{ height: `${Math.max(2, Number(value) / peak * 100)}%` }} /> : <span className={styles.missing}>—</span>}</span>
          <strong>{row.day_utc.slice(5)}</strong><small>{value == null ? row.coverage === "COMPLETE" ? "0" : pick("未采集", "No data") : number(value, 0)}</small>
        </button>; })}
      </div>
      <p className={styles.note}>{pick("缺失日期留空。部分覆盖的金额只是已观测小计；不代表平台全天或历史累计回购。", "Missing dates stay empty. Partial coverage shows only an observed subtotal, not full-day or lifetime buybacks.")}</p>
    </section>

    <section className={styles.panel}>
      <div className={styles.sectionHead}><h2>{pick("成交与证据", "Executions & evidence")}</h2><span>{selected ?? "—"} UTC</span></div>
      {eventError ? <p role="alert">{pick("明细读取失败，等待下一次自动读取。", "Could not load executions; waiting for the next automatic read.")}</p> : eventLoading || (runId && !displayed) ? <p role="status">{pick("正在读取明细…", "Loading executions…")}</p> : !runId ? <p>{pick("该日期尚无成交覆盖证明。", "No execution coverage is available for this date.")}</p> : <>
        <div className={styles.tableWrap}><table><thead><tr><th>{pick("成交时间 UTC", "Execution time UTC")}</th><th>HYPE</th><th>{pick("价格 USDC", "Price USDC")}</th><th>{pick("支出 USDC", "Paid USDC")}</th><th>{pick("手续费", "Fee")}</th><th>{pick("证据标识", "Evidence identity")}</th></tr></thead><tbody>{displayed?.items.map(event => <tr key={event.id}><td>{stamp(event.occurred_at).slice(11, 19)}</td><td>{event.quantity}</td><td>{event.execution_price ?? event.raw_fill?.px ?? "—"}</td><td>{event.payment_quantity}</td><td>{event.fee_quantity ?? event.raw_fill?.fee ?? "—"} {event.fee_asset ?? event.raw_fill?.feeToken ?? ""}</td><td><a target="_blank" rel="noreferrer" href={`${apiBase}/api/v1/buybacks/evidence/${event.id}`}>{event.provider_hash_status === "AVAILABLE" ? `${event.provider_hash?.slice(0, 12)}…` : `tid ${event.provider_trade_id ?? event.execution_index}`} ↗</a><small style={{ display: "block" }}>{event.raw_evidence_status === "AVAILABLE" ? pick("原始响应保留中（90天）", "Raw response retained (90 days)") : pick("原始响应已清理 · SHA-256保留", "Raw response pruned · SHA-256 retained")}</small></td></tr>)}</tbody></table></div>
        {displayed?.total === 0 && <p>{pick("此批次没有可计入的购买成交，请结合覆盖状态解读。", "No eligible purchases in this capture; interpret this alongside coverage.")}</p>}
        <div className={styles.pagination}><span>{displayed?.total ? `${offset + 1}–${offset + displayed.items.length} / ${displayed.total}` : "0 / 0"}</span><div><button disabled={offset === 0} onClick={() => { setOffset(Math.max(0, offset - 50)); setEventLoading(true); }}>{pick("上一页", "Previous")}</button><button disabled={displayed?.next_offset == null} onClick={() => { setOffset(displayed?.next_offset ?? 0); setEventLoading(true); }}>{pick("下一页", "Next")}</button></div></div>
      </>}
    </section>

    <section className={styles.method}>
      <h2>{pick("这些数字说明什么", "What these numbers mean")}</h2>
      <p>{pick("只收录官方 Assistance Fund 地址的 HYPE/USDC 买入成交。余额、转账、回购公告与销毁不会再次计入购买。此明细区仅覆盖 Hyperliquid，跨平台数据见上方。", "Only HYPE/USDC purchases by the official Assistance Fund are counted. Balances, transfers, announcements and burns are not additional purchases. This execution detail section covers Hyperliquid; see the multi-platform panel above.")}</p>
      <p>{pick("来源为 Hyperliquid 官方成交接口，保留最近 10,000 笔。完整标记要求请求未截断且可查到日期之前的成交；这不是独立节点的区块验证。美元估值尚未接入，USDC 不按 1 美元换算。", "The official API retains the latest 10,000 fills. Complete coverage requires unsaturated requests and a retained fill preceding the date. This is not independent block verification. USD valuation is unavailable; USDC is not assumed to equal one dollar.")}</p>
      <p>{pick("原始接口响应在 PostgreSQL 中保留 90 天，期满后仅清理原始 JSON；成交时间、数量、金额、手续费、provider trade ID、可用的 provider hash 与内容 SHA-256 永久保留。本策略不要求或声明异地存档。", "Raw API responses are retained in PostgreSQL for 90 days. After expiry only raw JSON is pruned; time, quantity, consideration, fees, provider trade ID, available provider hash and content SHA-256 remain. This policy neither requires nor claims off-site archival.")}</p>
      <a href="https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees" target="_blank" rel="noreferrer">{pick("官方回购机制 ↗", "Official mechanism ↗")}</a><a href="https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint" target="_blank" rel="noreferrer">{pick("数据接口与限制 ↗", "API & limits ↗")}</a>
    </section>
  </div>;
}
