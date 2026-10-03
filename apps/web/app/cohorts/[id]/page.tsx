import { notFound } from "next/navigation";
import { cohorts } from "@/lib/demo";
import { MetricCard, PageHeading, Panel, StatusBadge } from "@/components/UI";
import { Localized } from "@/components/Language";
import { bi } from "@/lib/i18n";
import { localizedMetadata } from "@/lib/seo";

export function generateStaticParams() { return [...cohorts.map(item => ({ id: item.id })), { id: "listing-brent" }]; }

export async function generateMetadata({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const cohort = cohorts.find(item => item.id === id);
  const label = cohort ? `${cohort.asset} ${cohort.type}` : id;
  return localizedMetadata({ path: `/cohorts/${id}`, zhTitle: `${label}（演示）`, enTitle: `${label} (Demo)`, zhDescription: "未上线 Cohort 的固定模拟证据详情。", enDescription: "Fixed demonstration evidence for an unpublished cohort.", noindex: true });
}

export default async function CohortDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const cohort = cohorts.find(item => item.id === id) ?? (id === "listing-brent" ? { id, asset: "BRENTOIL", type: "LISTING_COHORT", start: "09-10 15:12", elapsed: "2 / 365D", status: "PAUSED", eligibility: "INELIGIBLE", confidence: "UNVERIFIED", reason: "MAPPING_UNVERIFIED · FUNDING_SCHEMA_UNVERIFIED" } : null);
  if (!cohort) notFound();
  return <><PageHeading kicker="COHORT DETAIL" title={`${cohort.asset} · ${cohort.type}`} description={bi("固定实际数量、各时点新退出盘口、逐事件 carry 与原始证据的单笔审计视图。", "A position-level audit view of fixed quantities, fresh exit books at each timestamp, event-level carry and raw evidence.")} />
    <div className="metric-grid metric-grid-4"><MetricCard label={bi("模拟持有时长", "Simulated elapsed time")} value={cohort.elapsed} detail={bi(`模拟开仓 ${cohort.start} UTC`, `Simulated entry ${cohort.start} UTC`)} tone="info" /><MetricCard label={bi("实验状态", "Study status")} value={cohort.status} detail={bi("历史状态不可静默改写", "No silent rewriting")} tone="warning" /><MetricCard label={bi("是否可进入正式统计", "Eligible for production statistics")} value="NO" detail={cohort.reason} tone="critical" /><MetricCard label={bi("证据可信状态", "Evidence confidence")} value={cohort.confidence} detail={bi("仅 fixture 演示证据", "Fixture evidence only")} tone="muted" /></div>
    <div className="dashboard-grid"><Panel title={bi("四腿状态", "Four-Leg Status")} sub={bi("VAR funding 方向未验证", "VAR funding direction unverified")} className="span-2"><div className="leg-grid">{["VAR · LONG", "VAR · SHORT", "XYZ · LONG", "XYZ · SHORT"].map((leg, index) => <div key={leg}><span>{leg}</span><StatusBadge>{index < 2 ? "PAUSED" : "ACTIVE"}</StatusBadge><small>Entry $100K · quantity fixed</small></div>)}</div></Panel>
    <Panel title="Eligibility" sub={bi("每项失败原因可枚举", "Every failure reason is enumerable")}><ul className="check-list"><li><span>Mapping at entry</span><StatusBadge>NOT_TESTED</StatusBadge></li><li><span>Funding schema</span><StatusBadge>PAUSED</StatusBadge></li><li><span>30D elapsed</span><StatusBadge>NOT_TESTED</StatusBadge></li><li><span>Final immutable</span><StatusBadge>NOT_TESTED</StatusBadge></li></ul></Panel>
    <Panel title="Evidence Inspector" sub={bi("敏感字段已脱敏", "Sensitive fields are redacted")} className="span-3"><div className="evidence-grid"><div><small>KIND</small><strong>ENTRY_L2</strong></div><div><small>SOURCE</small><strong>fixture://hyperliquid/l2Book</strong></div><div><small>PAYLOAD HASH</small><strong className="mono">fixture:8c21</strong></div><div><small>QUANTITY</small><strong className="mono">998.201</strong></div><div><small>NOTIONAL</small><strong className="mono">$100,000</strong></div><div><small>VALIDATION</small><StatusBadge>NOT_TESTED</StatusBadge></div></div><small className="chart-note"><Localized zh="演示证据，不代表生产验证。" en="Demonstration evidence; not production validation." /></small></Panel></div>
  </>;
}
