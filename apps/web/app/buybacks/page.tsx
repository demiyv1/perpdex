import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";

export const metadata = {
  title: "价值捕获 · Value Capture",
  description: "对比 Hyperliquid、Variational、Aster 与 Lighter 的协议成交规模、可核验回购或金库参考数据。",
  alternates: { canonical: "/buybacks" },
};

export default function BuybacksPage() {
  return <ValueCaptureOverview />;
}
