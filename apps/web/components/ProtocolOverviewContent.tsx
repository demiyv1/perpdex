"use client";

import { useLanguage } from "@/components/Language";
import { RecentListingEvents } from "@/components/ListingTracker";
import { ResearchOverview } from "@/components/ResearchOverview";
import { Panel } from "@/components/UI";
import { ProtocolOverviewCards } from "@/components/ProtocolOverviewCards";
import type { ListingPage } from "@/components/ListingTracker";
import type { ResearchSnapshot } from "@/components/ResearchOverview";
import type { CaptureData } from "@/components/useCaptureData";

export type ProtocolOverviewInitialData = {
  research: ResearchSnapshot | null;
  capture: CaptureData | null;
  listings: ListingPage | null;
  researchError: string | null;
};

export function ProtocolOverviewContent({
  showHero = true,
  initialData = null,
}: {
  showHero?: boolean;
  initialData?: ProtocolOverviewInitialData | null;
} = {}) {
  const { pick } = useLanguage();
  return <>
    {showHero && <section className="overview-hero">
      <div className="hero-copy"><span>PERP DEX DATA · VARIATIONAL DEEP RESEARCH</span><h1><span>{pick("Perp DEX 数据研究", "Independent Perp DEX data")}</span><span>{pick("聚焦 Variational 深度研究", "focused on Variational")}</span></h1><p>{pick("perpdex.io 是独立的链上衍生品数据研究站，持续记录 Variational 的资金与融资费率、Long / Short OI、成交额、Swap 交易时段、OLP Settlement Pools 与协议金库，并用统一 UTC 口径对照 Hyperliquid、Aster 和 Lighter。所有指标明确区分官方 API、链上核验、推导计算与实验研究；本站不提供交易或托管服务。", "perpdex.io is an independent on-chain derivatives research site tracking Variational funding and financing rates, Long / Short OI, volume, Swap trading hours, OLP Settlement Pools and treasury data, with Hyperliquid, Aster and Lighter compared on a consistent UTC basis. Every metric distinguishes official APIs, on-chain verification, derived calculations and experimental research; the site provides no trading or custody service.")}</p><small className="hero-trustline">INDEPENDENT ANALYTICS · NO TRADING · NO CUSTODY</small></div>
    </section>}
    {showHero && <header className="overview-section-heading"><span>VARIATIONAL DEEP DIVE</span><h2>{pick("Variational 深度研究", "Variational deep research")}</h2><p>{pick("市场、上市、链上核验与长期持有成本是本站当前的主要研究范围。", "Markets, listings, on-chain verification and long-hold costs are the site's primary research scope.")}</p></header>}
    <ResearchOverview initialSnapshot={initialData?.research ?? null} initialError={initialData?.researchError ?? null} />
    <div className="dashboard-grid">
      <Panel title={pick("近期上市发现事件", "Recent Listing Discovery Events")} sub={pick("真实生产事件 · 首次发现不等于官方上市时间", "Live production events · first seen is not official listing time")} className="span-2"><RecentListingEvents initialPage={initialData?.listings ?? null} /></Panel>
      <Panel title={pick("总览口径", "Overview scope")} sub={pick("生产只读数据 · 60 秒刷新", "Production read-only data · 60-second refresh")}><div className="locked-result overview-method"><span className="lock-icon">◎</span><strong>{pick("证据优先", "Evidence first")}</strong><p>{pick("总览只汇总当前可读取的生产市场、实验与上市事件；缺失值保持 N/A，验证未完成时保持 PARTIAL。", "The overview only aggregates readable production market, study and listing-event data. Missing values remain N/A and incomplete validation remains PARTIAL.")}</p></div></Panel>
    </div>
    {showHero && <ProtocolOverviewCards initialData={initialData?.capture ?? null} />}
  </>;
}
