import { BuybackDashboard } from "@/components/BuybackDashboard";
import { ValueCaptureOverview } from "@/components/ValueCaptureOverview";

export const metadata = { title: "价值捕获 · Value Capture" };

export default function BuybacksPage() {
  return <><ValueCaptureOverview /><details style={{ marginTop: 32 }}><summary style={{ cursor: "pointer", padding: 16 }}>HYPE · 逐笔成交 / Execution evidence</summary><BuybackDashboard /></details></>;
}
