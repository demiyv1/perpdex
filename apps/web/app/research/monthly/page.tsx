import { MonthlyResearchCard, ResearchTabs } from "@/components/ResearchCatalog";
import { getMonthlyResearchReports } from "@/lib/monthly-research";
import { localizedMetadata, requestLocale } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({
    path: "/research/monthly",
    zhTitle: "Perp DEX 月度研究报告",
    enTitle: "Perp DEX Monthly Research",
    zhDescription: "PerpDEX 月度研究档案：持续记录 Perp DEX 的成交、持仓、资本、产品结构与价值捕获变化，并保留数据来源、观察窗口和方法限制。",
    enDescription: "The PerpDEX monthly research archive tracks trading, open interest, capital, product structure and value capture with explicit sources, observation windows and methodology limits.",
  });
}

export default async function MonthlyResearchPage() {
  const [locale, reports] = await Promise.all([requestLocale(), Promise.resolve(getMonthlyResearchReports())]);
  const years = [...new Set(reports.map(report => report.year))].sort((a, b) => b - a);
  return <main className="research-index">
    <header className="research-index-hero">
      <span>MONTHLY RESEARCH</span>
      <h1>{locale === "zh" ? "月度报告" : "Monthly Research"}</h1>
      <p>{locale === "zh"
        ? "持续记录 Perp DEX 的成交、持仓、资本、产品结构与价值捕获变化。所有报告均保留数据窗口、来源与方法限制。"
        : "Tracking changes in Perp DEX volume, open interest, capital, product structure and value capture. Every report preserves its data window, sources and methodological limits."}</p>
    </header>
    <ResearchTabs active="monthly" locale={locale} />
    <div className="monthly-archive">
      {years.map(year => <section key={year} aria-labelledby={`year-${year}`}>
        <h2 id={`year-${year}`}>{year}</h2>
        <div className="monthly-archive-list">
          {reports.filter(report => report.year === year).map(report => <MonthlyResearchCard key={report.slug} report={report} locale={locale} />)}
        </div>
      </section>)}
    </div>
  </main>;
}
