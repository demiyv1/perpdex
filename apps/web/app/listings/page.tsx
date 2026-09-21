import { ListingTracker } from "@/components/ListingTracker";
import { PageHeading, Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";

export const metadata = { title: "上市发现追踪 · Listings Discovery" };

export default function ListingsPage() {
  return <>
    <PageHeading
      kicker="LIVE LISTING DISCOVERY"
      title={bi("上市发现追踪", "Listings Discovery Tracker")}
      description={bi(
        "从 CarryScope 监测起点开始，持续记录市场首次发现、首次有效报价、连续缺失与重新出现；不把系统首次看到的时间冒充官方上市时间。",
        "Prospectively record first-seen markets, first valid quotes, confirmed absence and reappearance from the CarryScope monitoring baseline—without presenting system observation time as an official listing timestamp.",
      )}
    />
    <Panel
      title={bi("Variational 市场变更事件账本", "Variational Market Change Ledger")}
      sub={bi("真实生产数据 · append-only 事件 · 原始响应可追溯", "Live production data · append-only events · traceable raw evidence")}
    >
      <ListingTracker />
    </Panel>
  </>;
}
