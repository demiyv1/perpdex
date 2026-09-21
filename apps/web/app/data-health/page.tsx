import { DataHealthOverview } from "@/components/DataHealthOverview";
import { PageHeading } from "@/components/UI";
import { SwapScheduleHealth } from "@/components/SwapScheduleHealth";
import { bi } from "@/lib/i18n";

export const metadata = { title: "Data Health" };

export default function DataHealthPage() {
  return <><PageHeading kicker="DATA OPERATIONS" title={bi("Data Health 与 Audit", "Data Health & Audit")} description={bi("把来源、调度、schema、mapping、funding、cohort 与恢复状态统一放进发布门禁。", "Unify source, scheduling, schema, mapping, funding, cohort and recovery states in the publication gate.")} />
    <DataHealthOverview />
    <div className="dashboard-grid"><SwapScheduleHealth /></div>
  </>;
}
