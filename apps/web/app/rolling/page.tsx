import { EmptyState, MetricCard, PageHeading, Panel, StatusBadge } from "@/components/UI";
import { Localized } from "@/components/Language";
import { bi } from "@/lib/i18n";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/rolling", zhTitle: "Rolling 30D 研究（演示）", enTitle: "Rolling 30D Research (Demo)", zhDescription: "尚未公开上线的 Rolling 30D 研究演示页。", enDescription: "An unpublished demonstration of the Rolling 30D research workflow.", noindex: true });
}

export default function RollingPage() {
  return <><PageHeading kicker="ROLLING RESEARCH" title="Rolling 30D" description={bi("每天建立一笔 30D 虚拟持仓；当前只有 TEST fixture，production 机会和正式分母均为零。", "Create one 30-day simulated position daily. Only TEST fixtures exist today; production opportunities and denominators remain zero.")} />
    <div className="metric-grid"><MetricCard label={bi("进行中（演示）", "Active (demo)")} value="5" detail={bi("仅 TEST fixture", "TEST fixtures only")} tone="info" /><MetricCard label={bi("正式完成", "Production completed")} value="0" detail={bi("尚无生产样本", "No production sample")} tone="muted" /><MetricCard label={bi("可进入统计的正式样本", "Eligible production samples")} value="0" detail={bi("样本不足，禁止排名", "Insufficient sample; ranking blocked")} tone="critical" /><MetricCard label={bi("未完整样本（演示）", "Incomplete samples (demo)")} value="3" detail={bi("失败记录保留", "Failures retained")} tone="warning" /><MetricCard label={bi("测试 / 人工样本", "Test / manual samples")} value="8" detail={bi("不进入正式统计", "Excluded from production statistics")} tone="warning" /></div>
    <div className="dashboard-grid"><Panel title="Long / Short Win Rate" sub={bi("必须 n ≥ 10 eligible completed", "Requires n ≥ 10 eligible completed")} className="span-2"><EmptyState title="INSUFFICIENT_SAMPLE_SIZE" reason={bi("n = 0。fixture cohort 不进入 production stats，也不生成胜率。", "n = 0. Fixture cohorts are excluded from production statistics and no win rate is generated.")} /></Panel><Panel title="Venue Reliability" sub={bi("分子 / 分母 / 失败原因", "Numerator / denominator / failure reasons")}><div className="reliability"><strong>N/A</strong><p>0 / 0 valid production opportunities</p><StatusBadge>NOT_TESTED</StatusBadge></div></Panel><Panel title="Cost Distribution" sub={bi("演示分布只验证布局", "Demo distribution validates layout only")} className="span-3"><div className="distribution"><span style={{ height: "38%" }} /><span style={{ height: "62%" }} /><span style={{ height: "54%" }} /><span style={{ height: "76%" }} /><span style={{ height: "48%" }} /><span style={{ height: "68%" }} /><span style={{ height: "58%" }} /><span style={{ height: "44%" }} /></div><p className="chart-note"><Localized zh="没有赢家标签、没有首页排名。数值仅用于组件状态演示。" en="No winner labels and no homepage ranking. Values exist only to demonstrate component states." /></p></Panel></div>
  </>;
}
