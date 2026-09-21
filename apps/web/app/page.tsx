"use client";

import Link from "next/link";

import { Panel } from "@/components/UI";
import { useLanguage } from "@/components/Language";
import { RecentListingEvents } from "@/components/ListingTracker";
import { ResearchOverview } from "@/components/ResearchOverview";

export default function HomePage() {
  const { pick } = useLanguage();
  return <>
    <section className="overview-hero">
      <div className="hero-copy"><span>{pick("CarryScope 研究总览", "CarryScope Research Overview")}</span><h1><span>{pick("看见长期持有成本", "See long-hold costs")}</span><span>{pick("如何随时间生长", "evolve through time")}</span></h1><p>{pick("持续观察 Variational Swap 的自然净额、上市变化，以及同底层跨平台持有成本的证据完整性。", "Continuously observe Variational Swap netting, listing changes and the evidence quality of same-underlying cross-venue holding costs.")}</p><div className="hero-actions">{process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true" && <Link href="/buybacks">{pick("探索价值捕获", "Explore value capture")} <span>↗</span></Link>}<Link href="/markets">{pick("浏览市场", "Browse markets")} <span>→</span></Link></div></div>
      <div className="scope-field" aria-hidden="true"><div className="scope-axis" /><div className="scope-wave"><i /><i /><i /><i /><i /><i /><i /><i /></div><span>{pick("观察窗口", "Observation window")}</span><strong>{pick("持续运行", "Continuous")}</strong><small>UTC · evidence first</small></div>
    </section>
    <ResearchOverview />
    <div className="dashboard-grid">
      <Panel title={pick("近期上市发现事件", "Recent Listing Discovery Events")} sub={pick("真实生产事件 · 首次发现不等于官方上市时间", "Live production events · first seen is not official listing time")} className="span-2"><RecentListingEvents /></Panel>
      <Panel title={pick("总览口径", "Overview scope")} sub={pick("生产只读数据 · 60 秒刷新", "Production read-only data · 60-second refresh")}><div className="locked-result overview-method"><span className="lock-icon">◎</span><strong>{pick("证据优先", "Evidence first")}</strong><p>{pick("总览只汇总当前可读取的生产市场、实验与上市事件；缺失值保持 N/A，验证未完成时保持 PARTIAL。", "The overview only aggregates readable production market, study and listing-event data. Missing values remain N/A and incomplete validation remains PARTIAL.")}</p></div></Panel>
    </div>
  </>;
}
