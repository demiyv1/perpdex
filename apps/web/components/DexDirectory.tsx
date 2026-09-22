"use client";
import Link from "next/link";
import { useState } from "react";
import { dexes, type CapturePoint } from "@/lib/dex";
import { formatDecimal } from "@/lib/formatDecimal";
import { useLanguage } from "./Language";
import { ProtocolSpotlight } from "./ProtocolSpotlight";
import { useCaptureData } from "./useCaptureData";

const enabled = process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true";
function Spark({ points, vault }: { points: CapturePoint[]; vault: boolean }) {
  const values = points.map(point => Number(point[vault ? "balance" : "capture"] ?? NaN));
  const valid = values.filter(Number.isFinite), min = Math.min(...valid), max = Math.max(...valid);
  const path = values.map((value, index) => !Number.isFinite(value) ? "" : `${index === 0 || !Number.isFinite(values[index - 1]) ? "M" : "L"}${index * 110 / Math.max(1,values.length - 1)},${27 - (value - min) / (max - min || 1) * 24}`).join(" ");
  return <svg viewBox="0 0 114 32" aria-hidden="true"><path d={path} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" /></svg>;
}
export function DexDirectory() {
  const { pick } = useLanguage();
  const { platforms, loading, error, refresh } = useCaptureData(enabled);
  const [query, setQuery] = useState("");
  const records = dexes.map(dex => {
    const data = platforms.find(item => item.id === dex.id);
    const latest = data?.series.findLast(point => point.capture != null || point.balance != null);
    const current = data?.series.at(-1);
    return { dex, data, latest, current, behind: latest && latest.day !== current?.day };
  });
  const normalizedAvailable = platforms.some(platform =>
    platform.series.some(point => point.per_billion != null)
  );
  function exportCsv() {
    const rows = [["protocol", "date_utc", "unit", "buyback_or_treasury_change", "treasury_balance", "volume_usd", "capture_per_1b", "estimated", "coverage", "captured_at", "run_id"], ...platforms.flatMap(platform => platform.series.map(day => [platform.id,day.day,platform.unit,day.capture ?? "",day.balance ?? "",day.volume ?? "",day.per_billion ?? "",String(day.estimated),day.coverage,day.captured_at ?? "",day.run_id ?? ""]))];
    const csv = rows.map(row => row.map(cell => {
      const safe = /^[=+\-@\t\r]/.test(cell) ? `'${cell}` : cell;
      return `"${safe.replace(/"/g,'""')}"`;
    }).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF",csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a"); link.href = url; link.download = "carryscope-daily-30d.csv"; link.click();
    window.setTimeout(() => URL.revokeObjectURL(url),1000);
  }
  return <div className="product-overview">
    <header className="product-heading"><div><h1>{pick("协议总览", "Protocol overview")}</h1><p>{pick("回购、协议金库与价值捕获的每日观察。", "Daily buybacks, protocol treasury and value capture.")}</p></div><div className="product-actions"><button onClick={exportCsv} disabled={!platforms.length}>↓ {pick("导出 CSV", "Export CSV")}</button><button className="primary-action" onClick={refresh} disabled={loading || !enabled}>↻ {loading ? pick("读取中", "Loading") : pick("刷新", "Refresh")}</button></div></header>
    {error && <p className="directory-error" role="alert">{pick("数据刷新失败，保留上次结果。请重试。", "Refresh failed. Previous results are retained. Please retry.")}</p>}
    <section className="protocol-summary-grid" aria-label={pick("四个平台的最新已采集数据", "Latest captured data across four protocols")}>
      {records.map(({ dex,data,latest,behind }) => <Link className={`protocol-summary summary-${dex.id}`} key={dex.id} href={`/dex/${dex.id}`}>
        <header><span className={`protocol-glyph glyph-${dex.id}`} aria-hidden="true">{dex.mark}</span><strong>{dex.name}</strong><span className="summary-open">↗</span></header>
        <span className="summary-label">{dex.id === "variational" ? pick("协议金库余额", "Treasury balance") : pick("最近已采集日回购", "Latest captured daily buybacks")}</span>
        <div className="summary-number"><strong>{loading && !data ? "…" : formatDecimal(dex.id === "variational" ? latest?.balance : latest?.capture)}</strong><small>{data?.unit ?? (dex.id === "aster" ? "USDT" : "USDC")}</small></div>
        <div className="summary-bottom"><div><span>{latest?.day ?? pick("暂无成交记录", "No executions")}</span><small className={behind || !latest ? "data-lag" : ""}>{behind ? pick("最新日缺失", "Latest day missing") : !latest ? pick("等待数据", "Awaiting data") : latest.coverage === "COMPLETE" ? pick("该日完整", "Day complete") : pick("覆盖待核验", "Coverage unverified")}</small></div><Spark points={data?.series ?? []} vault={dex.id === "variational"} /></div>
      </Link>)}
    </section>
    {enabled ? <ProtocolSpotlight platforms={platforms} loading={loading} /> : <p className="directory-error">{pick("每日采集尚未启用。", "Daily collection is not enabled.")}</p>}
    <section className="directory-ledger">
      <header><div><h2>{pick("平台指标", "Protocol metrics")}</h2><p>{pick("显示各平台最近有效日，不将金库余额计作回购。", "Latest available day per protocol. Treasury balances are not buybacks.")}</p></div><label className="protocol-search"><span aria-hidden="true">⌕</span><input aria-label={pick("搜索平台", "Search protocols")} placeholder={pick("搜索平台…", "Search protocols…")} value={query} onChange={event => setQuery(event.target.value)} /></label></header>
      <div className="directory-table-scroll"><table><thead><tr><th>{pick("平台", "Protocol")}</th><th>{pick("回购支出", "Buyback spend")}</th><th>{pick("协议金库余额", "Treasury balance")}</th>{normalizedAvailable && <th>{pick("每 1B 成交捕获", "Capture / 1B traded")}</th>}<th>{pick("数据日期 / UTC", "Data date / UTC")}</th><th>{pick("已覆盖日期", "Covered dates")}</th><th /></tr></thead><tbody>{records.filter(({dex}) => `${dex.name} ${dex.symbol}`.toLowerCase().includes(query.trim().toLowerCase())).map(({dex,data,latest}) => <tr key={dex.id}><td><Link className="protocol-table-name" href={`/dex/${dex.id}`}><span className={`protocol-glyph glyph-${dex.id}`} aria-hidden="true">{dex.mark}</span><span><strong>{dex.name}</strong><small>{dex.symbol}</small></span></Link></td><td>{dex.id === "variational" ? <span className="cell-na">{pick("不适用", "N/A")}</span> : <>{formatDecimal(latest?.capture)} <small>{data?.unit}</small></>}</td><td>{dex.id === "variational" ? <>{formatDecimal(latest?.balance)} <small>USDC</small></> : <span className="cell-na">—</span>}</td>{normalizedAvailable && <td>{latest?.estimated && latest.per_billion != null ? "≈ " : ""}{formatDecimal(latest?.per_billion)}{latest?.per_billion != null && <small>{data?.unit} / 1B USD</small>}</td>}<td>{latest?.day ?? "—"}</td><td><span className="coverage-count">{data?.available_days ?? "—"}<small>/ 30</small></span></td><td><Link href={`/dex/${dex.id}/history`}>{pick("记录", "Records")} ↗</Link></td></tr>)}</tbody></table></div>
      {!records.some(({dex}) => `${dex.name} ${dex.symbol}`.toLowerCase().includes(query.trim().toLowerCase())) && <p className="directory-footnote">{pick("没有匹配的平台。", "No matching protocols.")}</p>}
      <div className="directory-footnote">{pick("稳定币保留原币单位；≈ 表示估算。已覆盖日期可能包含部分覆盖日，详见每日记录。", "Original stablecoin units; ≈ indicates estimates. Covered dates may include partial days; inspect daily records.")}</div>
    </section>
  </div>;
}
