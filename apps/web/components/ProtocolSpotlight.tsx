"use client";
import Link from "next/link";
import { useState } from "react";
import { dexes, type CapturePlatform, type DexId } from "@/lib/dex";
import { useLanguage } from "./Language";
import { CaptureTrend } from "./CaptureTrend";

const number = (value: string | null | undefined) => value == null ? "—" : Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 });
export function ProtocolSpotlight({ platforms, loading }: { platforms: CapturePlatform[]; loading: boolean }) {
  const { pick } = useLanguage();
  const [active, setActive] = useState<DexId>("aster");
  const [selected, setSelected] = useState<string | null>(null);
  const dex = dexes.find(item => item.id === active)!;
  const data = platforms.find(item => item.id === active);
  const field = active === "variational" ? "balance" : "capture";
  const point = data?.series.find(item => item.day === selected) ?? data?.series.findLast(item => item[field] != null) ?? data?.series.at(-1);
  const metric = active === "variational" ? pick("协议金库余额", "Protocol treasury balance") : pick("每日回购支出", "Daily buyback spending");
  return <section className="spotlight" aria-label={pick("协议价值趋势", "Protocol value trends")}>
    <div className="spotlight-chart" aria-busy={loading}>
      <header><span className="spotlight-kicker"><i />{dex.name} <span>/ {metric}</span></span><span className="spotlight-period">30D</span></header>
      <div className="spotlight-number"><strong>{number(point?.[field])}</strong><span>{data?.unit ?? (active === "aster" ? "USDT" : "USDC")}</span></div>
      <div className="spotlight-caption"><span>{loading ? pick("读取每日快照…", "Loading daily snapshots…") : `${point?.day ?? "—"} UTC`}</span><span>{point?.[field] == null ? pick("等待可核验数据", "Awaiting verified data") : point.coverage === "COMPLETE" ? pick("已采集 · 完整覆盖", "Captured · complete") : pick("部分覆盖或待核验", "Partial or unverified")}</span></div>
      <CaptureTrend points={data?.series ?? []} field={field} unit={data?.unit ?? ""} label={`${dex.name} ${metric}`} selectedDay={point?.day} dark />
      <div className="spotlight-chart-foot"><label>{pick("查看日期", "Inspect date")} <select aria-label={pick("首页曲线日期", "Overview chart date")} value={point?.day ?? ""} onChange={event => setSelected(event.target.value)}>{data?.series.map(day => <option key={day.day} value={day.day}>{day.day}{day[field] == null ? " · —" : ""}</option>)}</select></label><span>{pick("缺失日断线 · 金色点为部分覆盖", "Gaps = missing · amber = partial")}</span></div>
    </div>
    <aside className="spotlight-protocols"><header><span>01 — PROTOCOLS</span><h2>{pick("追踪价值流向", "Follow the value.")}</h2><p>{pick("从一次成交，到协议的每一天。", "From a single trade to every protocol day.")}</p></header>
      <div className="protocol-picker" role="group" aria-label={pick("选择首页协议", "Choose featured protocol")}>
        {dexes.map((item, index) => <button key={item.id} aria-pressed={active === item.id} onClick={() => { setActive(item.id); setSelected(null); }}><span className="protocol-picker-index">0{index + 1}</span><span className={`protocol-glyph glyph-${item.id}`} aria-hidden="true">{item.mark}</span><span><strong>{item.name}</strong><small>{item.symbol}</small></span><span className="protocol-picker-arrow">↗</span></button>)}
      </div>
      <div className="spotlight-context"><p>{active === "variational" ? pick("金库余额不是收入或实际回购。充值、转出与调拨都会影响余额。", "Treasury balances are not revenue or buybacks. Deposits and transfers also affect balances.") : active === "lighter" ? pick("实际成交接口需要授权。尚未取得可核验金额，空值不代表零回购。", "Execution access requires authorization. Missing amounts do not mean zero buybacks.") : pick("仅计入已采集的实际回购成交，支出保留原币单位。", "Captured executions only. Spending retains the original payment unit.")}</p><Link href={`/dex/${active}`}>{pick("进入", "Explore")} {dex.name}<span>→</span></Link></div>
    </aside>
  </section>;
}
