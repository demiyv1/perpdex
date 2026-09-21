import { Suspense } from "react";
import { MarketExplorer } from "@/components/MarketExplorer";
import { PageHeading, Panel } from "@/components/UI";
import { Localized } from "@/components/Language";
import { bi } from "@/lib/i18n";

export const metadata = { title: "Markets 与 Assets" };

export default async function MarketsPage({ searchParams }: { searchParams: Promise<{ view?: string }> }) {
  const params = await searchParams;
  const view = params.view === "swaps" ? "swaps" : "assets";
  return <><PageHeading kicker="LIVE MARKET REGISTRY" title={bi("Markets 与 Assets", "Markets & Assets")} description={bi("读取 Variational 官方公开市场统计，并兼容展示 Perp 当前周期资金费率与 Swap 双向融资费率；年化、周期费率与非年化点数均明确标注。", "Read official Variational market statistics and show current-period Perp funding alongside bilateral Swap financing, with annualized rates, period rates and non-annualized points labeled explicitly.")} /><Panel title={view === "assets" ? bi("资产聚合视图", "Asset Aggregate View") : bi("Swap 合约明细视图", "Swap Contract Detail View")} sub={bi("OI 单位 USDC · 年化费率标注 p.a. · 周期费率和价格点数标注非年化 · 正值支付、负值收取", "OI in USDC · annualized rates labeled p.a. · period rates and price points labeled non-annualized · positive means pay, negative means receive")}><Suspense fallback={<div className="market-loading"><Localized zh="正在准备市场视图…" en="Preparing market view…" /></div>}><MarketExplorer key={view} view={view} /></Suspense></Panel></>;
}
