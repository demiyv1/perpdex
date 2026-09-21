import { OlpMonitor } from "@/components/OlpMonitor";
import { PageHeading } from "@/components/UI";
import { bi } from "@/lib/i18n";

export const metadata = { title: "OLP Monitor · Test" };

export default function OlpPage() {
  return <><PageHeading kicker="INDEPENDENT ON-CHAIN VERIFICATION" title={bi("OLP 监视器（测试）", "OLP Monitor (Test)")} description={bi("独立验证 Variational TVL、Settlement Pools 资本流与用户 OI 失衡对应的 Implied OLP Exposure。所有不可完整验证的推论均明确标为 Derived 或 Experimental。", "Independently verify Variational TVL, Settlement Pool capital flows and the Implied OLP Exposure associated with user OI imbalance. Any inference that cannot be fully verified is labeled Derived or Experimental.")} /><OlpMonitor /></>;
}
