import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";
import { localizedMetadata } from "@/lib/seo";
import { prefetchValueCapture } from "@/lib/page-prefetch";

export function generateMetadata() {
  return localizedMetadata({
    path: "/buybacks",
    zhTitle: "Perp DEX 回购与价值捕获：Hyperliquid、Aster、Lighter",
    enTitle: "Perp DEX Buybacks and Value Capture",
    zhDescription: "对比 Hyperliquid、Aster、Lighter 的可核验回购和 Variational 金库实验参考，并按 UTC 日界统一展示成交额。",
    enDescription: "Compare verified Hyperliquid, Aster and Lighter buybacks with Variational treasury reference data on a consistent UTC-day basis.",
  });
}

export default async function BuybacksPage() {
  const initial = await prefetchValueCapture();
  return <ValueCaptureOverview initialData={initial.payload} />;
}
