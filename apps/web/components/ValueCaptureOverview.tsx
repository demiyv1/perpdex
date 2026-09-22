"use client";

import { useState, type CSSProperties } from "react";
import { useLanguage } from "./Language";
import styles from "./ValueCaptureOverview.module.css";

import { dexes, type CapturePoint as Point, type DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { CaptureTrend } from "./CaptureTrend";
import { useCaptureData } from "./useCaptureData";

const api = process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
const names: Record<string, string> = { hyperliquid: "Hyperliquid", aster: "Aster", lighter: "Lighter", variational: "Variational" };

export function ValueCaptureOverview({ platformId }: { platformId?: DexId } = {}) {
  const { pick } = useLanguage();
  const { platforms, error, loading, refresh } = useCaptureData();
  const [active, setActive] = useState<DexId>(platformId ?? "hyperliquid");
  const [mode, setMode] = useState<"capture" | "per_billion" | "balance">(platformId === "variational" ? "balance" : "capture");
  const [selected, setSelected] = useState<string | null>(null);
  const platform = platforms.find(p => p.id === active);
  const series = platform?.series ?? [];
  const latest = [...series].reverse().find(p => p.capture != null || p.balance != null);
  const point = series.find(p => p.day === selected) ?? latest ?? series.at(-1);
  const accent = dexes.find(dex => dex.id === active)?.color ?? "#16856f";
  const isVault = platform?.kind === "TREASURY_CHANGE";
  const normalizedAvailable = series.some(point => point.per_billion != null);
  const effectiveMode = mode === "per_billion" && !normalizedAvailable
    ? isVault ? "balance" : "capture"
    : mode;
  const title = effectiveMode === "balance" ? pick("协议金库余额", "Protocol treasury balance") : effectiveMode === "per_billion" ? pick("每 1B 成交的价值捕获", "Value capture per 1B traded") : isVault ? pick("协议金库日变化", "Daily treasury change") : pick("每日回购支出", "Daily buyback consideration");
  const reason = (p: Point | undefined) => {
    if (p?.reason === "VAR_COMPOSITE_PENDING") return pick("VAR 复合价值捕获模型待接入；金库余额和变化仅作观察，不用于计算实际价值捕获。", "VAR composite capture model is pending. Treasury balances and changes are observations, not realized capture.");
    if (p?.reason === "PUBLIC_FILLS_REQUIRE_AUTH") return pick("官方成交接口要求授权，实际回购金额暂缺。", "The official fills endpoint requires authorization; executed buyback amounts are unavailable.");
    if (p?.reason === "SNAPSHOT_WINDOW_MISMATCH") return pick("快照时间窗不匹配，不计算每 1B 指标。", "Snapshot windows do not match; no per-1B metric is calculated.");
    if (p?.per_billion != null && !p.estimated) return pick("使用同一时间窗口的捕获金额与成交量计算。", "Calculated from capture and volume in the same time window.");
    if (p?.per_billion != null) return pick("估算值：金库差值与官方滚动 24 小时成交量匹配，时点误差不超过 60 秒。", "Estimate: treasury changes paired with reported trailing 24h volume, within 60 seconds at the boundaries.");
    return pick("同窗口成交量或完整捕获数据尚缺，每 1B 指标留空。", "Matching-window volume or complete capture is missing; the per-1B metric stays empty.");
  };
  return <section className={styles.root} style={{ "--capture-accent": accent } as CSSProperties}>
    {!platformId && <header className={styles.heading}><div><span className={styles.eyebrow}>PROTOCOL INTELLIGENCE</span><h1>{pick("价值捕获", "Value capture")}</h1><p>{pick("追踪协议回购与金库变化，看清每一份成交的价值。", "Track protocol buybacks and treasury changes, one day at a time.")}</p></div><span className={styles.daily}>{pick("计划采集", "PLANNED CAPTURE")}<b>00:10 UTC</b></span></header>}
    {error && <p role="alert" className={styles.warning}>{pick("数据读取失败，请重试；下方保留此前结果。", "Could not refresh data. Previous results are retained.")}</p>}
    {loading && <p role="status">{pick("读取每日快照…", "Loading daily snapshots…")}</p>}
    {!platformId && <div className={styles.platforms}>{platforms.map(p => { const last = [...p.series].reverse().find(r => r.capture != null || r.balance != null); return <button key={p.id} className={p.id === active ? styles.platformActive : ""} aria-pressed={p.id === active} onClick={() => { setActive(p.id as DexId); setSelected(null); if (mode === "balance" && p.kind !== "TREASURY_CHANGE") setMode("capture"); }}><span className={styles.platformName}><i data-platform={p.id}>{p.token === "HYPE" ? "H" : p.token === "ASTER" ? "A" : p.token === "LIT" ? "L" : "V"}</i>{names[p.id]} <small>{p.token}</small></span><strong>{formatDecimal(p.kind === "TREASURY_CHANGE" ? last?.balance : last?.capture)} <small>{p.unit}</small></strong><span>{p.kind === "TREASURY_CHANGE" ? pick("金库余额", "Treasury balance") : pick("最近已采集日回购", "Latest captured daily buybacks")}</span><small>{last?.day ?? pick("等待成交数据", "Awaiting executions")} · {p.available_days}/30 {pick("天", "days")}</small></button>; })}</div>}
    <section className={styles.panel}>
      <div className={styles.plot}>
      <div className={styles.toolbar}><strong>{names[active]} <span className={styles.period}>30D</span></strong><div><button aria-pressed={effectiveMode === "capture"} onClick={() => setMode("capture")}>{isVault ? pick("金库变化", "Treasury change") : pick("回购支出", "Buyback spend")}</button>{normalizedAvailable && <button aria-pressed={effectiveMode === "per_billion"} onClick={() => setMode("per_billion")}>{pick("每 1B 成交", "Per 1B traded")}</button>}{isVault && <button aria-pressed={effectiveMode === "balance"} onClick={() => setMode("balance")}>{pick("金库余额", "Balance")}</button>}<button onClick={refresh}>{pick("刷新", "Refresh")}</button></div></div>
      <div className={styles.sectionHead}><h2>{title}</h2><span>{platform?.unit}{effectiveMode === "per_billion" ? " / 1B USD traded" : ""} · UTC</span></div>
      <div className={styles.leadValue}><strong>{effectiveMode === "per_billion" && point?.estimated && point.per_billion != null ? "≈ " : ""}{formatDecimal(point?.[effectiveMode])}</strong><span>{platform?.unit}{effectiveMode === "per_billion" ? " / 1B USD" : ""}</span><small>{point?.day ?? "—"} UTC</small></div>
      <CaptureTrend points={series} field={effectiveMode} unit={platform?.unit ?? ""} label={`${names[active]} ${title}`} selectedDay={point?.day} accent={active === "variational" ? "#a8c8ff" : active === "aster" ? "#e3d5ac" : "#c9f66b"} dark />
      <div className={styles.toolbar}><span>{pick("日期", "Date")}</span><select aria-label={pick("查看日期", "Inspect date")} value={point?.day ?? ""} onChange={e => setSelected(e.target.value)}>{series.map(p => <option key={p.day} value={p.day}>{p.day}{p.capture == null ? " · —" : ""}</option>)}</select><span>{pick("缺失日期断线；金色点表示部分覆盖。", "Gaps are missing days; amber points indicate partial coverage.")}</span></div>
      </div>
      <div className={styles.metrics}><article><label>{isVault ? pick("金库变化", "Treasury change") : pick("回购支出", "Buyback consideration")}</label><strong>{formatDecimal(point?.capture)} <small>{platform?.unit}</small></strong><p>{point?.day ?? "—"} · {point?.coverage === "COMPLETE" ? pick("已采集", "Captured") : pick("覆盖不足或缺失", "Partial or missing")}</p></article><article><label>{pick("对应成交额", "Matching volume")}</label><strong>{formatDecimal(point?.volume)} <small>USD</small></strong><p>{pick("同窗口数据，缺失时不推算", "Same-window data; missing values are not inferred")}</p></article>{normalizedAvailable ? <article><label>{pick("每 1B 成交价值捕获", "Capture per 1B traded")}</label><strong>{point?.estimated && point.per_billion != null ? "≈ " : ""}{formatDecimal(point?.per_billion)} <small>{platform?.unit}</small></strong><p>{pick("捕获金额 ÷ 成交额 × 1,000,000,000", "Capture ÷ volume × 1,000,000,000")}</p></article> : <article><label>{pick("标准化价值捕获", "Normalized value capture")}</label><strong>N/A</strong><p>{pick("等待同一时间窗的成交额与捕获数据", "Awaiting capture and volume from the same window")}</p></article>}</div>
      <p className={styles.note}>{reason(point)} {isVault && pick("金库变化受充值、转出和资金调拨影响，不等于会计收入或实际回购。", "Treasury changes include deposits, withdrawals and transfers; they are not accounting income or executed buybacks.")}</p>
      <details className={styles.method}><summary>{pick("数据口径与来源", "Methodology & sources")}</summary><p className={styles.note}>{pick("采集时间", "Captured at")}: {point?.captured_at ?? "—"} · {pick("稳定币按原币展示，不默认折算为美元。", "Stablecoin amounts retain their original units; no USD parity is assumed.")}</p>
      {platform && <a target="_blank" rel="noreferrer" href={platform.source}>{pick("机制与来源 ↗", "Method & source ↗")}</a>}{point?.run_id && <a style={{ marginLeft: 24 }} target="_blank" rel="noreferrer" href={`${api}/api/v1/buybacks/runs/${point.run_id}?limit=1`}>{pick("当日原始证据 ↗", "Daily evidence ↗")}</a>}
      </details>
    </section>
  </section>;
}
