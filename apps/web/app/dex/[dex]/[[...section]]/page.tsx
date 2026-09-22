import { Suspense } from "react";
import { notFound } from "next/navigation";
import { dexes, dexSections } from "@/lib/dex";
import { DexHeader } from "@/components/DexHeader";
import { DexHistory } from "@/components/DexHistory";
import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";
import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";
import { MarketExplorer } from "@/components/MarketExplorer";
import { ListingTracker } from "@/components/ListingTracker";
import { BuybackDashboard } from "@/components/BuybackDashboard";
import { VariationalDataHealth } from "@/components/VariationalDataHealth";
import { Localized } from "@/components/Language";
import { Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";

type Props = { params: Promise<{ dex: string; section?: string[] }>; searchParams: Promise<{ view?: string }> };
export async function generateMetadata({ params }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  return { title: dex ? `${dex.name} · ${dexSections(dex.id).find(tab => tab.slug === (section?.[0] ?? ""))?.en ?? "Protocol"}` : "DEX" };
}
export default async function DexPage({ params, searchParams }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  const current = section?.[0] ?? "";
  if (!dex || (section?.length ?? 0) > 1 || !dexSections(dex.id).some(tab => tab.slug === current)) notFound();
  const enabled = process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true";
  const needsDailyData = dex.id !== "variational" || current === "treasury" || current === "history";
  const view = (await searchParams).view === "swaps" ? "swaps" : "assets";
  return <><DexHeader id={dex.id} section={current} />
    {needsDailyData && !enabled ? <div className="empty-state"><Localized zh="每日采集尚未启用。" en="Daily collection is not enabled." /></div>
      : current === "history" ? <DexHistory key={dex.id} id={dex.id} />
      : current === "executions" ? <BuybackDashboard />
      : current === "markets" ? <Panel title={bi("Variational 市场", "Variational markets")} sub={bi("官方公开市场数据 · 费率单位逐项标注", "Official public market data · rate units labeled explicitly")}><Suspense fallback={<div className="market-loading">Loading…</div>}><MarketExplorer key={view} view={view} basePath="/dex/variational/markets" /></Suspense></Panel>
      : current === "listings" ? <Panel title={bi("市场发现与变更", "Market discovery & changes")} sub={bi("首次发现不等于官方上市时间", "First observed is not official listing time")}><ListingTracker /></Panel>
      : current === "data-health" ? <VariationalDataHealth />
      : dex.id === "variational" && current === "" ? <ProtocolOverviewContent />
      : <ValueCaptureOverview key={dex.id} platformId={dex.id} />}
  </>;
}
