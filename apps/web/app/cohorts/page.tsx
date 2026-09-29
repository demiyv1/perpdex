import { CohortExplorer } from "@/components/CohortExplorer";
import { MetricCard, PageHeading, Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/cohorts", zhTitle: "Cohort 队列（演示）", enTitle: "Cohort Registry (Demo)", zhDescription: "尚未公开上线的 Cohort 研究演示页。", enDescription: "An unpublished demonstration of the cohort research registry.", noindex: true });
}

export default function CohortsPage() {
  return <><PageHeading kicker="COHORT LEDGER" title={bi("Listing 与 Rolling Cohorts", "Listing & Rolling Cohorts")} description={bi("Listing 和 Rolling population 严格隔离；失败样本、运行类别、四腿状态与不合格原因全部可见。", "Listing and Rolling populations are strictly separated; failed samples, run classes, four-leg states and ineligibility reasons remain visible.")} />
    <div className="metric-grid metric-grid-4"><MetricCard label="Active" value="5" detail="TEST only" tone="info" /><MetricCard label="Completed" value="0" detail="production" tone="muted" /><MetricCard label="Incomplete" value="3" detail={bi("保留失败", "Failures retained")} tone="warning" /><MetricCard label="Eligible" value="0" detail={bi("禁止排名", "Ranking blocked")} tone="critical" /></div>
    <Panel title="Cohort Registry" sub={bi("固定 USD 100,000 · 四腿状态 · immutable final", "Fixed USD 100,000 · four-leg state · immutable final result")}><CohortExplorer /></Panel></>;
}
