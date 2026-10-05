import { Suspense } from "react";
import { notFound, permanentRedirect } from "next/navigation";
import { dexes, dexSections } from "@/lib/dex";
import { DexHeader } from "@/components/DexHeader";
import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";
import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";
import { ProtocolAccessPanel } from "@/components/ProtocolAccessPanel";
import { MarketExplorer } from "@/components/MarketExplorer";
import { SwapCostSimulator } from "@/components/SwapCostSimulator";
import { ListingTracker } from "@/components/ListingTracker";
import { BuybackDashboard } from "@/components/BuybackDashboard";
import { VariationalDataHealth } from "@/components/VariationalDataHealth";
import { VariationalOlpMonitor } from "@/components/VariationalOlpMonitor";
import type { OlpView } from "@/components/OlpMonitor";
import { Localized } from "@/components/Language";
import { Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";
import { breadcrumbSchema, localizedMetadata, localizedPath, requestLocale } from "@/lib/seo";
import { prefetchMarketPage, prefetchOlpPage, prefetchProtocolOverview, prefetchSwapCosts, prefetchValueCapture } from "@/lib/page-prefetch";

type Props = { params: Promise<{ dex: string; section?: string[] }>; searchParams: Promise<{ view?: string }> };

const variationalSeo: Record<string, {
  zhTitle: string;
  enTitle: string;
  zhDescription: string;
  enDescription: string;
}> = {
  "": {
    zhTitle: "Variational 数据看板：OI、成交额、TVL、Swap 与 OLP",
    enTitle: "Variational Data Dashboard: OI, Volume, TVL, Swaps & OLP",
    zhDescription: "独立追踪 Variational 的用户 OI、24H 成交额、TVL、Swap 市场、OLP 链上核验与协议金库，并标注来源和更新时间。",
    enDescription: "Independent Variational analytics for user OI, 24h volume, TVL, Swap markets, OLP on-chain verification and treasury data, with sources and timestamps.",
  },
  treasury: {
    zhTitle: "Variational 协议金库：USDC 余额、日增量与成交额",
    enTitle: "Variational Treasury: USDC Balance, Daily Change & Volume",
    zhDescription: "追踪 Variational Arbitrum 协议金库 USDC 余额、每日正向增量、Perp 与 Swap 成交额，以及每 10 亿美元成交额对应的实验参考值。",
    enDescription: "Track the Variational Arbitrum treasury USDC balance, positive daily changes, Perp and Swap volume, and the experimental reference per USD 1B traded.",
  },
  markets: {
    zhTitle: "Variational 市场数据：资金费率、Long/Short OI 与 Swap 状态",
    enTitle: "Variational Markets: Funding Rates, Long/Short OI & Swap Status",
    zhDescription: "查看 Variational 全部市场的 Long/Short OI、净敞口方向、24H 成交额、资金或融资费率，以及 Swap 开闭市和报价状态。",
    enDescription: "Explore Variational Long/Short OI, net exposure direction, 24h volume, funding or financing rates, and Swap trading and quote status across all markets.",
  },
  "swap-costs": {
    zhTitle: "Variational Swap 模拟交易成本：100K 多空方向成本与 BP",
    enTitle: "Variational Swap Simulated Trading Cost: $100K Long/Short Cost & BP",
    zhDescription: "一次查看 Variational 全部 Swap 的参考价、10 万美元 BID/ASK、做多与做空单边隐含执行成本、对应 BP 及往返完整价差，每 30 秒刷新本站快照。",
    enDescription: "Compare reference price, $100K BID/ASK, one-way Long and Short implied execution cost, BP and full round-trip spread across every Variational Swap, refreshed every 30 seconds.",
  },
  listings: {
    zhTitle: "Variational 新资产、市场变更与上市发现追踪",
    enTitle: "Variational New Markets, Listing Discovery & Changes",
    zhDescription: "持续记录 Variational 新资产首次发现、首次有效报价、移除与重新出现事件；系统发现时间不等于官方上市时间。",
    enDescription: "Track first discovery, first valid quote, removal and reappearance events for Variational markets. System observation time is not an official listing timestamp.",
  },
  settlements: {
    zhTitle: "Variational Settlement Pools 结算账本与资金流",
    enTitle: "Variational Settlement Pools Ledger & Fund Flows",
    zhDescription: "追踪 Variational Settlement Pools 的链上 USDC 余额、资金流与 OLP 资本往来，并保留来源与覆盖说明。",
    enDescription: "Track Variational Settlement Pools, on-chain USDC balances and OLP capital flows with source links and coverage notes.",
  },
  onchain: {
    zhTitle: "Variational 链上核验：TVL、Settlement Pools 与数据来源",
    enTitle: "Variational On-chain Verification",
    zhDescription: "对照 Variational 官方指标与 Arbitrum Settlement Pools 链上快照，区分链上核验、官方 API、推导计算和实验研究。",
    enDescription: "Compare Variational official metrics with Arbitrum Settlement Pool snapshots across verified, official, derived and experimental data layers.",
  },
  "onchain/olp": {
    zhTitle: "Variational OLP 资金核验：余额、外部净注资与 Pool 资金流",
    enTitle: "Variational OLP Capital Verification",
    zhDescription: "独立核验 Core OLP USDC 余额、非 Pool 地址外部流入与流出，并将外部净注资和 Settlement Pool 资金流分开说明。",
    enDescription: "Verify Core OLP USDC balances and external non-Pool inflows and outflows, with external net contribution kept separate from Settlement Pool flows.",
  },
  "onchain/exposure": {
    zhTitle: "Variational 推定 OLP 敞口与 OI 失衡",
    enTitle: "Variational Implied OLP Exposure & OI Imbalance",
    zhDescription: "基于 Variational 官方 Long/Short OI 展示用户失衡与推定 OLP 敞口，并明确区分模型推导与可核验仓位。",
    enDescription: "Explore user OI imbalance and Implied OLP Exposure derived from official Variational Long/Short OI, clearly separated from verified positions.",
  },
  "data-health": {
    zhTitle: "Variational 数据质量、采集状态与链路健康",
    enTitle: "Variational Data Quality, Collection Status & Pipeline Health",
    zhDescription: "查看 Variational 市场、Swap 时段、费率、链上回填与长期实验的数据新鲜度、Schema 状态、告警和验证进度。",
    enDescription: "Monitor freshness, schema status, alerts and validation progress for Variational markets, Swap schedules, rates, on-chain backfills and long-hold research.",
  },
};

export async function generateMetadata({ params }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  const requestedKey = section?.join("/") ?? "";
  const routeKey = dex?.id === "variational" && requestedKey === "olp" ? "onchain" : requestedKey;
  const current = routeKey.split("/")[0] ?? "";
  const tab = dex ? dexSections(dex.id).find(item => item.slug === current) : undefined;
  const canonical = dex ? `/dex/${dex.id}${routeKey ? `/${routeKey}` : ""}` : "/";
  const specific = dex?.id === "variational" ? variationalSeo[routeKey] : undefined;
  return localizedMetadata({
    path: canonical,
    zhTitle: specific?.zhTitle ?? (dex ? `${dex.name} ${tab?.zh ?? "协议数据"}` : "永续合约协议数据"),
    enTitle: specific?.enTitle ?? (dex ? `${dex.name} ${tab?.en ?? "Protocol Data"}` : "Perpetual DEX Data"),
    zhDescription: specific?.zhDescription ?? (dex
      ? `${dex.name} ${tab?.zh ?? "协议"}数据与独立研究，明确标注来源、时间、计算口径和验证状态。`
      : "独立的永续合约协议数据与研究。"),
    enDescription: specific?.enDescription ?? (dex
      ? `${dex.name} ${tab?.en ?? "protocol"} data and independent research with explicit sources, timestamps, definitions and validation status.`
      : "Independent perpetual DEX data and research."),
  });
}
export default async function DexPage({ params, searchParams }: Props) {
  const { dex: id, section } = await params;
  const dex = dexes.find(item => item.id === id);
  const routeKey = section?.join("/") ?? "";
  if (dex?.id === "variational" && routeKey === "olp") {
    const locale = await requestLocale();
    permanentRedirect(localizedPath("/dex/variational/onchain", locale));
  }
  const current = section?.[0] ?? "";
  const validOnchainChild = dex?.id === "variational" && (routeKey === "onchain/olp" || routeKey === "onchain/exposure");
  const validTopLevel = (section?.length ?? 0) <= 1 && !!dex && dexSections(dex.id).some(tab => tab.slug === current);
  if (!dex || (!validTopLevel && !validOnchainChild)) notFound();
  const enabled = process.env.NEXT_PUBLIC_BUYBACKS_ENABLED === "true";
  const needsDailyData = dex.id !== "variational" || current === "treasury";
  const view = (await searchParams).view === "swaps" ? "swaps" : "assets";
  const locale = await requestLocale();
  const tab = dexSections(dex.id).find(item => item.slug === current)!;
  const childLabel = routeKey === "onchain/olp"
    ? { zh: "OLP 资金核验", en: "OLP Capital Verification" }
    : routeKey === "onchain/exposure"
      ? { zh: "风险敞口", en: "Exposure" }
      : null;
  const breadcrumbs = breadcrumbSchema([
    { name: locale === "zh" ? "协议总览" : "Protocol overview", path: "/" },
    { name: dex.name, path: `/dex/${dex.id}` },
    ...(current ? [{ name: locale === "zh" ? tab.zh : tab.en, path: `/dex/${dex.id}/${current}` }] : []),
    ...(childLabel ? [{ name: locale === "zh" ? childLabel.zh : childLabel.en, path: `/dex/${dex.id}/${routeKey}` }] : []),
  ], locale);
  const marketInitial = current === "markets" ? await prefetchMarketPage(view) : null;
  const swapCostsInitial = current === "swap-costs" ? await prefetchSwapCosts() : null;
  const olpView: OlpView | null = routeKey === "settlements" ? "settlements"
    : routeKey === "onchain" ? "overview"
      : routeKey === "onchain/olp" ? "olp"
        : routeKey === "onchain/exposure" ? "exposure"
          : null;
  const olpInitial = olpView ? await prefetchOlpPage(olpView) : null;
  const overviewInitial = dex.id === "variational" && current === "" ? await prefetchProtocolOverview(false) : null;
  const valueCaptureInitial = enabled && needsDailyData && current !== "executions"
    ? await prefetchValueCapture()
    : null;
  return <><script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbs) }} /><DexHeader id={dex.id} section={current} routeKey={routeKey} />
    {current === "" && <ProtocolAccessPanel id={dex.id} />}
    {needsDailyData && !enabled ? <div className="empty-state"><Localized zh="每日采集尚未启用。" en="Daily collection is not enabled." /></div>
      : current === "executions" ? <BuybackDashboard />
      : current === "markets" ? <Panel title={bi("Variational 市场", "Variational markets")} sub={bi("官方公开市场数据 · 费率单位逐项标注", "Official public market data · rate units labeled explicitly")}><Suspense fallback={<div className="market-loading">Loading…</div>}><MarketExplorer key={view} view={view} basePath="/dex/variational/markets" initialPage={marketInitial?.payload ?? null} initialEtag={marketInitial?.etag ?? null} initialError={marketInitial?.error ?? null} /></Suspense></Panel>
      : current === "swap-costs" ? <Panel title={bi("模拟交易成本（swap）", "Simulated Trading Cost (Swap)")} sub={bi("全部 Swap · 100K 多空方向吃单成本 · 30 秒页面刷新", "All Swaps · $100K directional taker cost · 30-second page refresh")}><SwapCostSimulator initialData={swapCostsInitial?.payload ?? null} initialEtag={swapCostsInitial?.etag ?? null} initialError={swapCostsInitial?.error ?? null} /></Panel>
      : current === "listings" ? <Panel title={bi("市场发现与变更", "Market discovery & changes")} sub={bi("首次发现不等于官方上市时间", "First observed is not official listing time")}><ListingTracker /></Panel>
      : olpView ? <VariationalOlpMonitor view={olpView} initialData={olpInitial?.data ?? null} initialError={olpInitial?.error ?? null} />
      : current === "data-health" ? <VariationalDataHealth />
      : dex.id === "variational" && current === "" ? <ProtocolOverviewContent showHero={false} initialData={overviewInitial} />
      : <ValueCaptureOverview key={dex.id} platformId={dex.id} initialData={valueCaptureInitial?.payload ?? null} />}
  </>;
}
