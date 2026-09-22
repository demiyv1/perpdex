"use client";
import Link from "next/link";
import { useState } from "react";
import { dexes, type CapturePlatform, type DexId } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { useLanguage } from "./Language";
import { CaptureTrend } from "./CaptureTrend";

export function ProtocolSpotlight({ platforms, loading }: { platforms: CapturePlatform[]; loading: boolean }) {
  const { pick } = useLanguage();
  const [active, setActive] = useState<DexId>("hyperliquid");
  const [selected, setSelected] = useState<string | null>(null);
  const [mode, setMode] = useState<"native" | "per_billion">("native");
  const dex = dexes.find(item => item.id === active)!;
  const data = platforms.find(item => item.id === active);
  const normalizedAvailable = data?.series.some(point => point.per_billion != null) ?? false;
  const effectiveMode = mode === "per_billion" && !normalizedAvailable ? "native" : mode;
  const field = effectiveMode === "per_billion" ? "per_billion" : active === "variational" ? "balance" : "capture";
  const point = data?.series.find(item => item.day === selected) ?? data?.series.findLast(item => item.capture != null || item.balance != null) ?? data?.series.at(-1);
  const metric = effectiveMode === "per_billion" ? pick("每 1B 成交价值捕获", "Capture per 1B traded") : active === "variational" ? pick("协议金库余额", "Protocol treasury balance") : pick("每日回购支出", "Daily buyback spending");
  return <section className="analysis-grid" aria-label={pick("趋势与数据覆盖", "Trends and data coverage")}>
    <div className="analysis-chart" aria-busy={loading}>
      <header><h2>{pick("价值捕获趋势", "Value capture trends")}</h2><span className="window-badge">30D · UTC</span></header>
      <div className="analysis-tabs" role="group" aria-label={pick("切换趋势平台", "Switch chart protocol")}>{dexes.map(item => <button key={item.id} onClick={() => { setActive(item.id); setSelected(null); }} aria-pressed={active === item.id}>{item.symbol}</button>)}</div>
      <div className="analysis-controls"><div><span>{dex.name} / {metric}</span><strong>{point?.estimated && effectiveMode === "per_billion" && point.per_billion != null ? "≈ " : ""}{formatDecimal(point?.[field])}<small>{data?.unit ?? ""}{effectiveMode === "per_billion" ? " / 1B USD" : ""}</small></strong></div><div className="metric-switch" role="group" aria-label={pick("趋势指标", "Trend metric")}><button aria-pressed={effectiveMode === "native"} onClick={() => setMode("native")}>{active === "variational" ? pick("金库", "Treasury") : pick("回购", "Buybacks")}</button>{normalizedAvailable && <button aria-pressed={effectiveMode === "per_billion"} onClick={() => setMode("per_billion")}>{pick("每 1B", "Per 1B")}</button>}</div></div>
      <CaptureTrend points={data?.series ?? []} field={field} unit={data?.unit ?? ""} label={`${dex.name} ${metric}`} selectedDay={point?.day} height={220} accent={active === "variational" ? "#a99cfc" : active === "aster" ? "#e8bf80" : "#72d9b8"} dark />
      <div className="analysis-chart-foot"><select aria-label={pick("首页曲线日期", "Overview chart date")} value={point?.day ?? ""} onChange={event => setSelected(event.target.value)}>{data?.series.map(day => <option key={day.day} value={day.day}>{day.day}{day[field] == null ? " · —" : ""}</option>)}</select><Link href={`/dex/${active}`}>{pick("平台详情", "Protocol details")} ↗</Link></div>
    </div>
    <aside className="coverage-panel"><header><h2>{pick("采集覆盖", "Collection coverage")}</h2><Link href="/dex/variational/data-health" aria-label={pick("查看数据健康", "View data health")}>↗</Link></header><p>{pick("最近 30 个 UTC 日 · 从左到右", "Last 30 UTC days · oldest to newest")}</p>
      <div className="coverage-rows">{dexes.map(item => { const platform = platforms.find(row => row.id === item.id); return <div key={item.id}><header><span>{item.name}</span><span><b>{platform?.available_days ?? "—"}</b> / 30</span></header><div className="coverage-cells" aria-label={`${item.name} ${platform?.available_days ?? "—"}/30`}>{Array.from({length:30},(_,index) => { const day=platform?.series[index]; const status = day?.coverage === "COMPLETE" ? "complete" : day?.capture != null || day?.balance != null ? "partial" : "missing"; return <button key={day?.day ?? index} className={status} disabled={!day} aria-label={`${item.name} ${day?.day ?? index} · ${day?.coverage ?? "UNKNOWN"}`} aria-pressed={active === item.id && point?.day === day?.day} onClick={() => { setActive(item.id); setSelected(day?.day ?? null); }} title={day ? `${day.day} · ${day.coverage}` : pick("尚未读取", "Not loaded")} />; })}</div></div>; })}</div>
      <div className="coverage-legend"><span><i className="complete" />{pick("完整", "Complete")}</span><span><i className="partial" />{pick("部分 / 待核验", "Partial / unverified")}</span><span><i className="missing" />{pick("缺失", "Missing")}</span></div>
      <div className="coverage-notice"><span>ⓘ</span><p>{active === "lighter" ? pick("Lighter 成交接口需要授权，回购金额暂缺。", "Lighter executions require authorization; amounts are unavailable.") : active === "variational" ? pick("VAR 复合价值捕获待接入；当前仅展示金库观察数据，每 1B 指标留空。", "VAR composite capture is pending. Treasury observations remain available; the per-1B metric stays empty.") : effectiveMode === "per_billion" ? pick("同窗口成交量或完整回购数据不足时，每 1B 指标留空。", "Per-1B values stay empty without matching volume and complete capture.") : pick("未采集日期不补零。部分覆盖的数据不代表完整日回购。", "Missing days are not zero-filled. Partial records are not full-day buybacks.")}</p></div>
      <Link className="coverage-detail" href={`/dex/${active}/history`}>{pick("核查每日记录", "Inspect daily records")} →</Link>
    </aside>
  </section>;
}
