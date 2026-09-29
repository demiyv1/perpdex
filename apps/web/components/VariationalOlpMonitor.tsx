import { bi } from "@/lib/i18n";
import { Localized } from "./Language";
import { OlpMonitor, type OlpOverviewInitialData } from "./OlpMonitor";
import { PageHeading } from "./UI";

export function VariationalOlpMonitor({ initialData = null, initialError = null }: { initialData?: OlpOverviewInitialData | null; initialError?: string | null } = {}) {
  return <>
    <PageHeading
      level={2}
      kicker="INDEPENDENT ON-CHAIN VERIFICATION"
      title={bi("链上核验数据", "On-chain Verification Data")}
      description={bi(
        "独立验证 Variational TVL、Settlement Pools 资本流与用户 OI 失衡对应的 Implied OLP Exposure。所有不可完整验证的推论均明确标为 Derived 或 Experimental。",
        "Independently verify Variational TVL, Settlement Pool capital flows and the Implied OLP Exposure associated with user OI imbalance. Any inference that cannot be fully verified is labeled Derived or Experimental.",
      )}
    />
    <div className="market-alert olp-snapshot-note">
      <strong>SNAPSHOT TIMING</strong>
      <Localized zh="链上快照时间可能会导致数据有一定的偏差。" en="Differences in on-chain snapshot timing may cause minor data discrepancies." />
    </div>
    <OlpMonitor initialData={initialData} initialError={initialError} />
  </>;
}
