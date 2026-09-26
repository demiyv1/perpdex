"use client";

import { useLanguage } from "@/components/Language";
import { RecentListingEvents } from "@/components/ListingTracker";
import { ResearchOverview } from "@/components/ResearchOverview";
import { Panel } from "@/components/UI";
import { ProtocolOverviewCards } from "@/components/ProtocolOverviewCards";

export function ProtocolOverviewContent({ showHero = true }: { showHero?: boolean } = {}) {
  const { pick } = useLanguage();
  return <>
    {showHero && <section className="overview-hero">
      <div className="hero-copy"><span>{pick("CarryScope 协议研究", "CarryScope Protocol Research")}</span><h1><span>{pick("用统一口径读懂", "Understand derivatives")}</span><span>{pick("衍生品协议", "through comparable evidence")}</span></h1><p>{pick("这是一个独立研究看板：用同一 UTC 日界比较协议规模、价值捕获与资金成本，并把官方数据、链上核验和推导指标明确分开。", "An independent research dashboard that compares protocol scale, value capture and holding costs on the same UTC-day basis, while separating official data, on-chain verification and derived metrics.")}</p></div>
      <div className="scope-field" aria-hidden="true"><div className="scope-axis" /><div className="scope-wave"><i /><i /><i /><i /><i /><i /><i /><i /></div><span>{pick("覆盖协议", "Protocols")}</span><strong>4 · {pick("统一日界", "one UTC basis")}</strong><small>UTC · evidence first</small></div>
    </section>}
    {showHero && <ProtocolOverviewCards />}
    {showHero && <header className="overview-section-heading"><span>VARIATIONAL DEEP DIVE</span><h2>{pick("Variational 深度研究", "Variational deep research")}</h2><p>{pick("市场、上市、链上核验与长期持有成本是 CarryScope 当前的主要研究范围。", "Markets, listings, on-chain verification and long-hold costs are CarryScope's primary research scope.")}</p></header>}
    <ResearchOverview />
    <div className="dashboard-grid">
      <Panel title={pick("近期上市发现事件", "Recent Listing Discovery Events")} sub={pick("真实生产事件 · 首次发现不等于官方上市时间", "Live production events · first seen is not official listing time")} className="span-2"><RecentListingEvents /></Panel>
      <Panel title={pick("总览口径", "Overview scope")} sub={pick("生产只读数据 · 60 秒刷新", "Production read-only data · 60-second refresh")}><div className="locked-result overview-method"><span className="lock-icon">◎</span><strong>{pick("证据优先", "Evidence first")}</strong><p>{pick("总览只汇总当前可读取的生产市场、实验与上市事件；缺失值保持 N/A，验证未完成时保持 PARTIAL。", "The overview only aggregates readable production market, study and listing-event data. Missing values remain N/A and incomplete validation remains PARTIAL.")}</p></div></Panel>
    </div>
  </>;
}
