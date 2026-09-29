import { Suspense } from "react";
import { notFound } from "next/navigation";
import { dexes, dexSections } from "@/lib/dex";
import { DexHeader } from "@/components/DexHeader";
import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";
import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";
import { ProtocolAccessPanel } from "@/components/ProtocolAccessPanel";
import { MarketExplorer } from "@/components/MarketExplorer";
import { ListingTracker } from "@/components/ListingTracker";
import { BuybackDashboard } from "@/components/BuybackDashboard";
import { VariationalDataHealth } from "@/components/VariationalDataHealth";
import { VariationalOlpMonitor } from "@/components/VariationalOlpMonitor";
import { Localized } from "@/components/Language";
import { Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";
import { breadcrumbSchema, localizedMetadata, requestLocale } from "@/lib/seo";
import { prefetchMarketPage, prefetchOlpOverview, prefetchProtocolOverview, prefetchValueCapture } from "@/lib/page-prefetch";

type Props = { params: Promise<{ dex: string; section?: string[] }>; searchParams: Promise<{ view?: string }> };
export async function generateMetadata({ params }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  const current = section?.[0] ?? "";
  const tab = dex ? dexSections(dex.id).find(item => item.slug === current) : undefined;
  const canonical = dex ? `/dex/${dex.id}${current ? `/${current}` : ""}` : "/";
  return localizedMetadata({
    path: canonical,
    zhTitle: dex ? `${dex.name} ${tab?.zh ?? "协议数据"}` : "永续合约协议数据",
    enTitle: dex ? `${dex.name} ${tab?.en ?? "Protocol Data"}` : "Perpetual DEX Data",
    zhDescription: dex
      ? `${dex.name} ${tab?.zh ?? "协议"}数据与独立研究，明确标注来源、时间、计算口径和验证状态。`
      : "独立的永续合约协议数据与研究。",
    enDescription: dex
      ? `${dex.name} ${tab?.en ?? "protocol"} data and independent research with explicit sources, timestamps, definitions and validation status.`
      : "Independent perpetual DEX data and research.",
  });
}
export default async function DexPage({ params, searchParams }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  const current = section?.[0] ?? "";
  if (!dex || (section?.length ?? 0) > 1 || !dexSections(dex.id).some(tab => tab.slug === current)) notFound();
  const enabled = process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true";
  const needsDailyData = dex.id !== "variational" || current === "treasury";
  const view = (await searchParams).view === "swaps" ? "swaps" : "assets";
  const locale = await requestLocale();
  const tab = dexSections(dex.id).find(item => item.slug === current)!;
  const breadcrumbs = breadcrumbSchema([
    { name: locale === "zh" ? "协议总览" : "Protocol overview", path: "/" },
    { name: dex.name, path: `/dex/${dex.id}` },
    ...(current ? [{ name: locale === "zh" ? tab.zh : tab.en, path: `/dex/${dex.id}/${current}` }] : []),
  ], locale);
  const marketInitial = current === "markets" ? await prefetchMarketPage(view) : null;
  const olpInitial = current === "olp" ? await prefetchOlpOverview() : null;
  const overviewInitial = dex.id === "variational" && current === "" ? await prefetchProtocolOverview(false) : null;
  const valueCaptureInitial = enabled && needsDailyData && current !== "executions"
    ? await prefetchValueCapture()
    : null;
  return <><script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbs) }} /><DexHeader id={dex.id} section={current} />
    {current === "" && <ProtocolAccessPanel id={dex.id} />}
    {needsDailyData && !enabled ? <div className="empty-state"><Localized zh="每日采集尚未启用。" en="Daily collection is not enabled." /></div>
      : current === "executions" ? <BuybackDashboard />
      : current === "markets" ? <Panel title={bi("Variational 市场", "Variational markets")} sub={bi("官方公开市场数据 · 费率单位逐项标注", "Official public market data · rate units labeled explicitly")}><Suspense fallback={<div className="market-loading">Loading…</div>}><MarketExplorer key={view} view={view} basePath="/dex/variational/markets" initialPage={marketInitial?.payload ?? null} initialEtag={marketInitial?.etag ?? null} initialError={marketInitial?.error ?? null} /></Suspense></Panel>
      : current === "listings" ? <Panel title={bi("市场发现与变更", "Market discovery & changes")} sub={bi("首次发现不等于官方上市时间", "First observed is not official listing time")}><ListingTracker /></Panel>
      : current === "olp" ? <VariationalOlpMonitor initialData={olpInitial?.data ?? null} initialError={olpInitial?.error ?? null} />
      : current === "data-health" ? <VariationalDataHealth />
      : dex.id === "variational" && current === "" ? <ProtocolOverviewContent showHero={false} initialData={overviewInitial} />
      : <ValueCaptureOverview key={dex.id} platformId={dex.id} initialData={valueCaptureInitial?.payload ?? null} />}
  </>;
}
