"use client";
import { LocalizedLink as Link } from "./LocalizedLink";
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
  const field = effectiveMode === "per_billion" ? "per_billion" : "capture";
  const point = data?.series.find(item => item.day === selected) ?? data?.series.findLast(item => item.capture != null || item.volume != null) ?? data?.series.at(-1);
  const metric = effectiveMode === "per_billion" ? pick("每 1B 成交价值", "Value per 1B traded") : active === "variational" ? pick("金库正向余额增量（实验）", "Positive treasury balance change (experimental)") : pick("每日回购支出", "Daily buyback spending");
  return <section className="analysis-grid" aria-label={pick("趋势与数据覆盖", "Trends and data coverage")}>
    <div className="analysis-chart" aria-busy={loading}>
      <header><h2>{pick("价值捕获趋势", "Value capture trends")}</h2><span className="window-badge">90D · UTC</span></header>
      <div className="analysis-tabs" role="group" aria-label={pick("切换趋势平台", "Switch chart protocol")}>{dexes.map(item => <button key={item.id} onClick={() => { setActive(item.id); setSelected(null); }} aria-pressed={active === item.id}>{item.symbol}</button>)}</div>
      <div className="analysis-controls"><div><span>{dex.name} / {metric}</span><strong>{point?.estimated && effectiveMode === "per_billion" && point.per_billion != null ? "≈ " : ""}{formatDecimal(point?.[field])}<small>{data?.unit ?? ""}{effectiveMode === "per_billion" ? " / 1B USD" : ""}</small></strong></div><div className="metric-switch" role="group" aria-label={pick("趋势指标", "Trend metric")}><button aria-pressed={effectiveMode === "native"} onClick={() => setMode("native")}>{pick("回购", "Buybacks")}</button>{normalizedAvailable && <button aria-pressed={effectiveMode === "per_billion"} onClick={() => setMode("per_billion")}>{pick("每 1B", "Per 1B")}</button>}</div></div>
      <CaptureTrend points={data?.series ?? []} field={field} unit={data?.unit ?? ""} label={`${dex.name} ${metric}`} selectedDay={point?.day} height={220} accent={active === "variational" ? "#a99cfc" : active === "aster" ? "#e8bf80" : "#72d9b8"} dark />
      <div className="analysis-chart-foot"><select aria-label={pick("首页曲线日期", "Overview chart date")} value={point?.day ?? ""} onChange={event => setSelected(event.target.value)}>{data?.series.map(day => <option key={day.day} value={day.day}>{day.day}{day[field] == null ? " · —" : ""}</option>)}</select><Link href={`/dex/${active}`}>{pick("平台详情", "Protocol details")} ↗</Link></div>
    </div>
    <aside className="coverage-panel"><header><h2>{pick("采集覆盖", "Collection coverage")}</h2><Link href="/dex/variational/data-health" aria-label={pick("查看数据健康", "View data health")}>↗</Link></header><p>{pick("最近 90 个 UTC 日 · 从左到右", "Last 90 UTC days · oldest to newest")}</p>
      <div className="coverage-rows">{dexes.map(item => { const platform = platforms.find(row => row.id === item.id); return <div key={item.id}><header><span>{item.name}</span><span><b>{platform?.available_days ?? "—"}</b> / 90</span></header><div className="coverage-cells" aria-label={`${item.name} ${platform?.available_days ?? "—"}/90`}>{Array.from({length:90},(_,index) => { const day=platform?.series[index]; const status = day?.coverage === "COMPLETE" ? "complete" : day?.capture != null || day?.volume != null ? "partial" : "missing"; return <button key={day?.day ?? index} className={status} disabled={!day} aria-label={`${item.name} ${day?.day ?? index} · ${day?.coverage ?? "UNKNOWN"}`} aria-pressed={active === item.id && point?.day === day?.day} onClick={() => { setActive(item.id); setSelected(day?.day ?? null); }} title={day ? `${day.day} · ${day.coverage}` : pick("尚未读取", "Not loaded")} />; })}</div></div>; })}</div>
      <div className="coverage-legend"><span><i className="complete" />{pick("完整", "Complete")}</span><span><i className="partial" />{pick("部分 / 待核验", "Partial / unverified")}</span><span><i className="missing" />{pick("缺失", "Missing")}</span></div>
      <div className="coverage-notice"><span>ⓘ</span><p>{active === "lighter" ? pick("Lighter 回购金额来自 DefiLlama Holders Revenue 日度汇总，表示 Treasury 在市场买回 LIT 的美元金额；不是销毁数量，缺失日期不会补零。", "Lighter buyback value comes from DefiLlama Holders Revenue daily aggregates and represents USD spent by the treasury buying LIT in the market; it is not a burn measure, and missing days are not zero-filled.") : active === "variational" ? pick("该指标仅为协议金库每日正向余额增量的实验参考；充值、调拨等会改变余额，因此不是经审计收入或真实回购。", "This metric is only an experimental reference based on positive daily treasury balance changes; deposits and transfers also change balances, so it is not audited revenue or an executed buyback.") : effectiveMode === "per_billion" ? pick("同窗口成交量或完整回购数据不足时，每 1B 指标留空。", "Per-1B values stay empty without matching volume and complete capture.") : pick("未采集日期不补零。部分覆盖的数据不代表完整日回购。", "Missing days are not zero-filled. Partial records are not full-day buybacks.")}</p></div>
      <Link className="coverage-detail" href={`/dex/${active}`}>{pick("查看平台详情", "View protocol details")} →</Link>
    </aside>
  </section>;
}
