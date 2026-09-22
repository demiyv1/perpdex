"use client";
import Link from "next/link";
import type { CSSProperties } from "react";
import { dexes } from "@/lib/dex";
import { useLanguage } from "./Language";
import { useCaptureData } from "./useCaptureData";

const enabled = process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true";
const number = (value: string | null | undefined) => value == null ? "—" : Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });

export function DexDirectory() {
  const { pick } = useLanguage();
  const { platforms, loading, error, refresh } = useCaptureData(enabled);
  const records = dexes.map(dex => {
    const data = platforms.find(item => item.id === dex.id);
    const latest = data?.series.findLast(point => point.capture != null || point.balance != null);
    return { dex, data, latest };
  });
  return <div className="dex-directory">
    <header className="directory-heading"><div><span className="directory-eyebrow">CARRYSCOPE / PROTOCOL DATA</span><h1>{pick("DEX 数据总览", "DEX intelligence")}</h1><p>{pick("从协议出发，追踪回购、金库与市场变化。", "Follow buybacks, treasury and market activity, protocol by protocol.")}</p></div>{enabled && <Link className="directory-action" href="/buybacks">{pick("跨平台价值捕获", "Cross-protocol value capture")} ↗</Link>}</header>
    <div className="directory-strip"><span><b>04</b> {pick("独立 DEX 板块", "DEX workspaces")}</span><span><b>30D</b> {pick("滚动观察窗口", "rolling window")}</span><span><b>UTC</b> {pick("日快照口径", "daily snapshots")}</span><button onClick={refresh} disabled={loading || !enabled}>{loading ? pick("读取中…", "Loading…") : pick("刷新数据 ↻", "Refresh ↻")}</button></div>
    {error && <p className="directory-error" role="alert">{pick("快照读取失败，当前保留上次结果。请重试。", "Snapshot refresh failed. Previous results are retained. Please retry.")}</p>}
    <section className="dex-card-grid" aria-label={pick("DEX 独立板块", "DEX workspaces")}>
      {records.map(({ dex, data, latest }) => <article key={dex.id} className="dex-entry" style={{ "--dex-accent": dex.color } as CSSProperties}>
        <div className="dex-entry-identity"><span className="dex-avatar">{dex.mark}</span><div><h2>{dex.name}</h2><span>{dex.symbol}</span></div><span className="dex-entry-arrow">↗</span></div>
        <p>{pick(dex.zh, dex.en)}</p>
        <div className="dex-entry-value"><span>{dex.id === "variational" ? pick("最近金库余额", "Latest treasury balance") : pick("最近已采集日回购", "Latest captured daily buybacks")}</span><strong>{number(dex.id === "variational" ? latest?.balance : latest?.capture)} <small>{data?.unit ?? (dex.id === "aster" ? "USDT" : "USDC")}</small></strong></div>
        <div className="dex-entry-meta"><span>{latest?.day ?? pick("暂无可核验金额", "No verified amount")}</span><span>{data ? `${data.available_days}/30` : "—/30"} {pick("天", "days")}</span></div>
        {(enabled || dex.id === "variational") ? <Link className="dex-entry-link" href={`/dex/${dex.id}`}>{pick("进入板块", "Open workspace")}<span>→</span></Link> : <span className="dex-entry-link">{pick("采集尚未启用", "Collection is disabled")}</span>}
      </article>)}
    </section>
    <section className="directory-ledger"><header><div><h2>{pick("每日数据覆盖", "Daily data coverage")}</h2><p>{pick("金额保留原币单位。回购支出与金库余额按各自口径展示，不混合排名。", "Amounts retain their original units. Buybacks and treasury balances are separate measures, not a combined ranking.")}</p></div><span>LAST 30 UTC DAYS</span></header>
      <div className="directory-table-scroll"><table><thead><tr><th>{pick("协议", "Protocol")}</th><th>{pick("观测口径", "Measure")}</th><th>{pick("已覆盖日期", "Covered dates")}</th><th>{pick("最近有效日", "Latest valid day")}</th><th>{pick("每 1B 成交捕获", "Capture / 1B traded")}</th><th>{pick("查看", "Explore")}</th></tr></thead><tbody>{records.map(({ dex, data, latest }) => <tr key={dex.id}><td><strong>{dex.name}</strong><small>{dex.symbol}</small></td><td>{dex.id === "variational" ? pick("协议金库", "Protocol treasury") : pick("实际回购", "Executed buybacks")}</td><td><div className="coverage-track" aria-label={data ? `${data.available_days}/30` : pick("尚未读取", "Not loaded")}><i style={{ width: `${(data?.available_days ?? 0) / 30 * 100}%`, background: dex.color }} /></div><small>{data ? `${data.available_days} / 30` : "— / 30"} {pick("天", "days")}</small></td><td>{latest?.day ?? "—"}</td><td>{latest?.estimated && latest.per_billion != null ? "≈ " : ""}{number(latest?.per_billion)}{latest?.per_billion != null && <small>{data?.unit} / 1B USD</small>}</td><td>{enabled ? <Link href={`/dex/${dex.id}/history`}>{pick("每日记录", "Daily records")} ↗</Link> : "—"}</td></tr>)}</tbody></table></div>
      <div className="directory-footnote">{pick("覆盖天数不代表每一天均完整。部分覆盖、缺失日期与原始证据可在各 DEX 的每日记录中核查。", "Covered dates may include partial days. Inspect completeness, missing dates and source evidence in each DEX workspace.")}</div>
    </section>
    <div className="directory-bottom"><Link href="/experiments/long-hold"><span>01 / RESEARCH</span><h3>{pick("长期持有成本对照", "Long-hold cost study")} ↗</h3><p>{pick("Variational Swap × TradeXYZ Perp · 模拟持仓与成本证据", "Variational Swap × TradeXYZ Perp · simulated positions and cost evidence")}</p></Link><Link href="/methodology"><span>02 / METHODOLOGY</span><h3>{pick("理解每一个数字", "Understand every number")} ↗</h3><p>{pick("回购、金库、时间窗口与缺失数据的统一说明", "Definitions, treasury scope, time windows and missing data")}</p></Link></div>
  </div>;
}
