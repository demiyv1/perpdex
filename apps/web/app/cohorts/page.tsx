import { CohortExplorer } from "@/components/CohortExplorer";
import { MetricCard, PageHeading, Panel } from "@/components/UI";
import { bi } from "@/lib/i18n";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/cohorts", zhTitle: "Cohort 队列（演示）", enTitle: "Cohort Registry (Demo)", zhDescription: "尚未公开上线的 Cohort 研究演示页。", enDescription: "An unpublished demonstration of the cohort research registry.", noindex: true });
}

export default function CohortsPage() {
  return <><PageHeading kicker="COHORT LEDGER" title={bi("Listing 与 Rolling Cohorts", "Listing & Rolling Cohorts")} description={bi("Listing 和 Rolling population 严格隔离；失败样本、运行类别、四腿状态与不合格原因全部可见。", "Listing and Rolling populations are strictly separated; failed samples, run classes, four-leg states and ineligibility reasons remain visible.")} />
    <div className="metric-grid metric-grid-4"><MetricCard label={bi("进行中（演示）", "Active (demo)")} value="5" detail={bi("仅 TEST fixture", "TEST fixtures only")} tone="info" /><MetricCard label={bi("正式完成", "Production completed")} value="0" detail={bi("尚无生产样本", "No production sample")} tone="muted" /><MetricCard label={bi("未完整样本（演示）", "Incomplete samples (demo)")} value="3" detail={bi("失败记录保留", "Failures retained")} tone="warning" /><MetricCard label={bi("可进入统计的正式样本", "Production samples eligible for statistics")} value="0" detail={bi("样本不足，禁止排名", "Insufficient sample; ranking blocked")} tone="critical" /></div>
    <Panel title="Cohort Registry" sub={bi("固定 USD 100,000 · 四腿状态 · immutable final", "Fixed USD 100,000 · four-leg state · immutable final result")}><CohortExplorer /></Panel></>;
}
