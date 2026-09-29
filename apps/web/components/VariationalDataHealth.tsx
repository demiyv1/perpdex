import { bi } from "@/lib/i18n";
import { DataHealthOverview } from "./DataHealthOverview";
import { SwapScheduleHealth } from "./SwapScheduleHealth";
import { PageHeading } from "./UI";

export function VariationalDataHealth() {
  return <>
    <PageHeading
      level={2}
      kicker="DATA OPERATIONS"
      title={bi("Data Health 与 Audit", "Data Health & Audit")}
      description={bi(
        "把 Variational 的来源、调度、schema、mapping、funding、cohort 与恢复状态统一放进发布门禁。",
        "Unify Variational source, scheduling, schema, mapping, funding, cohort and recovery states in the publication gate.",
      )}
    />
    <DataHealthOverview />
    <div className="dashboard-grid"><SwapScheduleHealth /></div>
  </>;
}
