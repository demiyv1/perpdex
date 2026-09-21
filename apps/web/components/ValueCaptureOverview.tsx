"use client";

import { useEffect, useState } from "react";
import Decimal from "decimal.js";
import { useLanguage } from "./Language";
import styles from "./ValueCaptureOverview.module.css";

type Point = { day: string; capture: string | null; balance: string | null; volume: string | null; per_billion: string | null; coverage: string; run_id: string | null; captured_at: string | null; reason: string; estimated: boolean };
type Platform = { id: string; token: string; unit: string; kind: string; source: string; series: Point[]; available_days: number };
const api = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
const format = (value: string | null | undefined) => value == null ? "—" : new Decimal(value).toNumber().toLocaleString(undefined, { maximumFractionDigits: 2 });
const names: Record<string, string> = { hyperliquid: "Hyperliquid", aster: "Aster", lighter: "Lighter", variational: "Variational" };

export function ValueCaptureOverview() {
  const { pick } = useLanguage();
  const [platforms, setPlatforms] = useState<Platform[]>([]);
  const [active, setActive] = useState("hyperliquid");
  const [mode, setMode] = useState<"capture" | "per_billion" | "balance">("capture");
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`${api}/api/v1/value-capture`, { signal: controller.signal, cache: "no-store" })
      .then(async response => { if (!response.ok) throw Error(); return response.json(); })
      .then(result => { setPlatforms(result.data.platforms); setError(false); setLoading(false); })
      .catch(() => { if (!controller.signal.aborted) { setError(true); setLoading(false); } });
    return () => controller.abort();
  }, [refresh]);
  const platform = platforms.find(p => p.id === active);
  const series = platform?.series ?? [];
  const latest = [...series].reverse().find(p => p.capture != null || p.balance != null);
  const point = series.find(p => p.day === selected) ?? latest ?? series.at(-1);
  const values = series.map(p => p[mode] == null ? null : Number(p[mode]));
  const finite = values.filter((v): v is number => v != null && Number.isFinite(v));
  const low = Math.min(0, ...finite), high = Math.max(1, ...finite);
  const x = (i: number) => 76 + i * (874 / 29);
  const y = (v: number) => 210 - (v - low) / (high - low) * 175;
  const path = values.map((v, i) => v == null ? "" : `${i === 0 || values[i - 1] == null ? "M" : "L"}${x(i)},${y(v)}`).join(" ");
  const accent = active === "aster" ? "#7355dc" : active === "variational" ? "#4076c3" : "#16856f";
  const isVault = platform?.kind === "TREASURY_CHANGE";
  const title = mode === "balance" ? pick("协议金库余额", "Protocol treasury balance") : mode === "per_billion" ? pick("每 1B 成交的价值捕获", "Value capture per 1B traded") : isVault ? pick("协议金库日变化", "Daily treasury change") : pick("每日回购支出", "Daily buyback consideration");
  const reason = (p: Point | undefined) => {
    if (p?.reason === "PUBLIC_FILLS_REQUIRE_AUTH") return pick("官方成交接口要求授权，实际回购金额暂缺。", "The official fills endpoint requires authorization; executed buyback amounts are unavailable.");
    if (p?.reason === "SNAPSHOT_WINDOW_MISMATCH") return pick("快照时间窗不匹配，不计算每 1B 指标。", "Snapshot windows do not match; no per-1B metric is calculated.");
    if (p?.per_billion != null) return pick("估算值：金库差值与官方滚动 24 小时成交量匹配，时点误差不超过 60 秒。", "Estimate: treasury changes paired with reported trailing 24h volume, within 60 seconds at the boundaries.");
    return pick("同窗口成交量或完整捕获数据尚缺，每 1B 指标留空。", "Matching-window volume or complete capture is missing; the per-1B metric stays empty.");
  };
  return <section className={styles.root}>
    <header className={styles.heading}><div><span className={styles.eyebrow}>PROTOCOL INTELLIGENCE</span><h1>{pick("价值捕获", "Value capture")}</h1><p>{pick("追踪协议回购与金库变化，看清每一份成交的价值。", "Track protocol buybacks and treasury changes, one day at a time.")}</p></div><span className={styles.daily}>{pick("计划采集", "PLANNED CAPTURE")}<b>00:10 UTC</b></span></header>
    {error && <p role="alert" className={styles.warning}>{pick("数据读取失败，请重试；下方保留此前结果。", "Could not refresh data. Previous results are retained.")}</p>}
    {loading && <p role="status">{pick("读取每日快照…", "Loading daily snapshots…")}</p>}
    <div className={styles.platforms}>{platforms.map(p => { const last = [...p.series].reverse().find(r => r.capture != null || r.balance != null); return <button key={p.id} className={p.id === active ? styles.platformActive : ""} aria-pressed={p.id === active} onClick={() => { setActive(p.id); setSelected(null); if (mode === "balance" && p.kind !== "TREASURY_CHANGE") setMode("capture"); }}><span className={styles.platformName}><i data-platform={p.id}>{p.token === "HYPE" ? "H" : p.token === "ASTER" ? "✳" : p.token === "LIT" ? "L" : "V"}</i>{names[p.id]} <small>{p.token}</small></span><strong>{format(p.kind === "TREASURY_CHANGE" ? last?.balance : last?.capture)} <small>{p.unit}</small></strong><span>{p.kind === "TREASURY_CHANGE" ? pick("金库余额", "Treasury balance") : pick("最近已采集日回购", "Latest captured daily buybacks")}</span><small>{last?.day ?? pick("等待成交数据", "Awaiting executions")} · {p.available_days}/30 {pick("天", "days")}</small></button>; })}</div>
    <section className={styles.panel}>
      <div className={styles.toolbar}><strong>{names[active]} <span className={styles.period}>30D</span></strong><div><button aria-pressed={mode === "capture"} onClick={() => setMode("capture")}>{isVault ? pick("金库变化", "Treasury change") : pick("回购支出", "Buyback spend")}</button><button aria-pressed={mode === "per_billion"} onClick={() => setMode("per_billion")}>{pick("每 1B 成交", "Per 1B traded")}</button>{isVault && <button aria-pressed={mode === "balance"} onClick={() => setMode("balance")}>{pick("金库余额", "Balance")}</button>}<button onClick={() => { setRefresh(r => r + 1); setLoading(true); }}>{pick("刷新", "Refresh")}</button></div></div>
      <div className={styles.sectionHead}><h2>{title}</h2><span>{platform?.unit}{mode === "per_billion" ? " / 1B USD traded" : ""} · UTC</span></div>
      <div className={styles.lineChart}><svg viewBox="0 0 1000 250" role="img" aria-label={`${names[active]} ${title}, ${series[0]?.day ?? ""} – ${series.at(-1)?.day ?? ""}`}>
        {[0, .5, 1].map(t => { const v = low + (high - low) * t; return <g key={t}><line x1="76" x2="950" y1={y(v)} y2={y(v)} stroke="#ebeaf0" strokeDasharray="3 5" /><text x="66" y={y(v) + 4} textAnchor="end" fill="#8d919e" fontSize="11">{Intl.NumberFormat(undefined, { notation: "compact" }).format(v)}</text></g>; })}
        <path d={path} fill="none" stroke={accent} strokeWidth="2.5" />
        {series.map((p, i) => values[i] == null ? null : <circle key={p.day} cx={x(i)} cy={y(values[i]!)} r={p.day === point?.day ? 5 : 2.5} fill={p.coverage === "PARTIAL" ? "#e2b873" : accent}><title>{p.day}: {format(p[mode])} {platform?.unit} · {p.coverage}</title></circle>)}
        {[0, 7, 14, 21, 29].map(i => <text key={i} x={x(i)} y="238" textAnchor="middle" fill="#8d919e" fontSize="12">{series[i]?.day.slice(5)}</text>)}
        {!finite.length && <text x="510" y="118" textAnchor="middle" fill="#8d919e" fontSize="15">{pick("等待可核验的同口径数据", "Awaiting comparable, verifiable data")}</text>}
      </svg></div>
      <div className={styles.toolbar}><span>{pick("日期", "Date")}</span><select aria-label={pick("查看日期", "Inspect date")} value={point?.day ?? ""} onChange={e => setSelected(e.target.value)}>{series.map(p => <option key={p.day} value={p.day}>{p.day}{p.capture == null ? " · —" : ""}</option>)}</select><span>{pick("缺失日期断线；金色点表示部分覆盖。", "Gaps are missing days; amber points indicate partial coverage.")}</span></div>
      <div className={styles.metrics}><article><label>{isVault ? pick("金库变化", "Treasury change") : pick("回购支出", "Buyback consideration")}</label><strong>{format(point?.capture)} <small>{platform?.unit}</small></strong><p>{point?.day ?? "—"} · {point?.coverage === "COMPLETE" ? pick("已采集", "Captured") : pick("覆盖不足或缺失", "Partial or missing")}</p></article><article><label>{pick("对应成交额", "Matching volume")}</label><strong>{format(point?.volume)} <small>USD</small></strong><p>{pick("同窗口数据，缺失时不推算", "Same-window data; missing values are not inferred")}</p></article><article><label>{pick("每 1B 成交价值捕获", "Capture per 1B traded")}</label><strong>{point?.estimated && point.per_billion != null ? "≈ " : ""}{format(point?.per_billion)} <small>{platform?.unit}</small></strong><p>{pick("捕获金额 ÷ 成交额 × 1,000,000,000", "Capture ÷ volume × 1,000,000,000")}</p></article></div>
      <p className={styles.note}>{reason(point)} {isVault && pick("金库变化受充值、转出和资金调拨影响，不等于会计收入或实际回购。", "Treasury changes include deposits, withdrawals and transfers; they are not accounting income or executed buybacks.")}</p>
      <details className={styles.method}><summary>{pick("数据口径与来源", "Methodology & sources")}</summary><p className={styles.note}>{pick("采集时间", "Captured at")}: {point?.captured_at ?? "—"} · {pick("稳定币按原币展示，不默认折算为美元。", "Stablecoin amounts retain their original units; no USD parity is assumed.")}</p>
      {platform && <a target="_blank" rel="noreferrer" href={platform.source}>{pick("机制与来源 ↗", "Method & source ↗")}</a>}{point?.run_id && <a style={{ marginLeft: 24 }} target="_blank" rel="noreferrer" href={`${api}/api/v1/buybacks/runs/${point.run_id}?limit=1`}>{pick("当日原始证据 ↗", "Daily evidence ↗")}</a>}
      </details>
    </section>
  </section>;
}
