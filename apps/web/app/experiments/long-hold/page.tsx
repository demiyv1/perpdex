import { LongHoldExperiment } from "@/components/LongHoldExperiment";
import { PageHeading, Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";
import { breadcrumbSchema, localizedMetadata, requestLocale } from "@/lib/seo";
import { prefetchLongHold } from "@/lib/page-prefetch";

export function generateMetadata() {
  return localizedMetadata({
    path: "/experiments/long-hold",
    zhTitle: "Variational Swap vs TradeXYZ Perp 长期持有成本实验",
    enTitle: "Variational Swap vs TradeXYZ Perp Long-Hold Cost Study",
    zhDescription: "通过四腿模拟持仓，对比 Variational Swap 与 TradeXYZ Perp 的融资费率、资金费率、执行成本和长期稳定性。",
    enDescription: "A four-leg simulated study comparing Variational Swap financing with TradeXYZ Perp funding, execution costs and long-run stability.",
  });
}

export default async function LongHoldPage({
  searchParams,
}: {
  searchParams: Promise<{ asset?: string | string[] }>;
}) {
  const locale = await requestLocale();
  const rawAsset = (await searchParams).asset;
  const requestedAsset = typeof rawAsset === "string" ? rawAsset : null;
  const initial = await prefetchLongHold(requestedAsset);
  const breadcrumbs = breadcrumbSchema([
    { name: locale === "zh" ? "协议总览" : "Overview", path: "/" },
    { name: locale === "zh" ? "长期持有成本实验" : "Long-Hold Cost Study", path: "/experiments/long-hold" },
  ], locale);
  return <><script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbs) }} /><PageHeading kicker="SWAP–PERP LONG-HOLD COST STUDY" title={bi("Swap vs Perp 长期持有成本对照实验", "Swap vs Perp Long-Hold Cost Study")} description={bi("对比 Variational Swap 与 TradeXYZ 永续合约在 Long / Short 双向长期持有下的融资成本、执行成本与稳定性；所有结果均为模拟研究。", "Compare financing costs, execution costs and stability for long-running Long / Short positions in Variational Swaps and TradeXYZ perpetuals. All results are simulated research.")} /><Panel title={bi("1M 双平台长期对照持仓", "$1M Cross-Venue Long-Hold Positions")} sub={bi("实验概览 → 实验目录 → 已选择实验详情 · 四腿固定数量 · 事件账本可下载", "Study overview → directory → selected study detail · fixed four-leg quantity · downloadable event ledger")}><LongHoldExperiment initialExperiments={initial.experiments} initialDetail={initial.detail} initialSelected={initial.selected} initialError={initial.error} /></Panel></>;
}
