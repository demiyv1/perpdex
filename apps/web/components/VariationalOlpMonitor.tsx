import { bi } from "@/lib/i18n";
import { Localized } from "./Language";
import { OlpMonitor, type OlpOverviewInitialData, type OlpView } from "./OlpMonitor";
import { OnchainNavigation } from "./OnchainNavigation";
import { PageHeading } from "./UI";

export function VariationalOlpMonitor({ view, initialData = null, initialError = null }: { view: OlpView; initialData?: OlpOverviewInitialData | null; initialError?: string | null }) {
  const content = view === "settlements" ? {
    kicker: "PUBLIC ON-CHAIN LEDGER",
    title: bi("Settlement Pools 链上资金记录", "Settlement Pools On-chain Records"),
    description: bi(
      "追踪 Variational Settlement Pools 的链上 USDC 余额、资金流与 OLP 资本往来。",
      "Track Variational Settlement Pools, on-chain USDC balances and OLP capital flows with source links and coverage notes.",
    ),
  } : view === "olp" ? {
    kicker: "OLP CAPITAL VERIFICATION",
    title: bi("OLP 余额、外部注资与 Pool 资金流", "OLP Balance, External Contribution & Pool Flows"),
    description: bi("独立核验 Core OLP 与非 Pool 地址的外部资金流，并与 Settlement Pool 注资和回流分开；地址身份与资金用途不能仅凭转账确认。", "Independently verify external Core OLP flows with non-Pool addresses, separately from Settlement Pool funding and returns; transfers alone do not prove counterparty identity or purpose."),
  } : view === "exposure" ? {
    kicker: "DERIVED EXPOSURE",
    title: bi("OI 失衡与推定 OLP 敞口", "OI Imbalance & Implied OLP Exposure"),
    description: bi("基于官方 Long/Short OI 推导方向失衡；Implied OLP Exposure 不是已核验的外部仓位。", "Derive directional imbalance from official Long/Short OI. Implied OLP Exposure is not a verified external position."),
  } : {
    kicker: "INDEPENDENT ON-CHAIN VERIFICATION",
    title: bi("链上核验总览", "On-chain Verification Overview"),
    description: bi("对照 Variational 官方数据与 Arbitrum 链上 Settlement Pools 快照，并清晰区分链上事实、官方数据、推导指标和实验研究。", "Compare Variational official data with Arbitrum Settlement Pool snapshots while separating on-chain facts, official data, derived metrics and experimental research."),
  };
  return <>
    <PageHeading
      level={2}
      kicker={content.kicker}
      title={content.title}
      description={content.description}
    />
    {view !== "settlements" && <OnchainNavigation />}
    {view === "settlements" && <div className="market-alert olp-ledger-caveat"><strong>SCOPE</strong><Localized zh="本账本展示公开链上资金记录，不等同于完整交易、仓位、杠杆或盈亏账本。" en="This ledger shows public on-chain fund records. It is not a complete ledger of trades, positions, leverage or profit and loss." /></div>}
    <div className="market-alert olp-snapshot-note">
      <strong>SNAPSHOT TIMING</strong>
      <Localized zh="链上快照时间可能会导致数据有一定的偏差。" en="Differences in on-chain snapshot timing may cause minor data discrepancies." />
    </div>
    <OlpMonitor view={view} initialData={initialData} initialError={initialError} />
  </>;
}
