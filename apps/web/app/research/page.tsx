import { MonthlyResearchCard, ResearchTabs, ThematicResearchList } from "@/components/ResearchCatalog";
import { getMonthlyResearchReports } from "@/lib/monthly-research";
import { getResearchArticles } from "@/lib/research";
import { localizedMetadata, requestLocale } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({
    path: "/research",
    zhTitle: "独立研究",
    enTitle: "Independent Research",
    zhDescription: "基于公开 API、链上数据与可复核计算，对 Perp DEX 的增长、市场结构、价值捕获与机制变化进行持续观察。",
    enDescription: "Independent research using public APIs, on-chain data and reproducible calculations to observe Perp DEX growth, market structure, value capture and mechanism changes.",
  });
}

export default async function ResearchIndexPage() {
  const [locale, reports, articles] = await Promise.all([
    requestLocale(),
    Promise.resolve(getMonthlyResearchReports()),
    Promise.resolve(getResearchArticles()),
  ]);
  return <main className="research-index">
    <header className="research-index-hero">
      <span>PERP DEX · INDEPENDENT RESEARCH</span>
      <h1>{locale === "zh" ? "独立研究" : "Independent Research"}</h1>
      <p>{locale === "zh"
        ? "基于公开 API、链上数据与可复核计算，对 Perp DEX 的增长、市场结构、价值捕获与机制变化进行持续观察。"
        : "Ongoing observation of Perp DEX growth, market structure, value capture and mechanism changes using public APIs, on-chain data and reproducible calculations."}</p>
    </header>
    <ResearchTabs active="all" locale={locale} />

    <section className="research-section-block" aria-labelledby="monthly-heading">
      <header className="research-section-heading">
        <div><span>MONTHLY RESEARCH</span><h2 id="monthly-heading">{locale === "zh" ? "月度报告" : "Monthly Research"}</h2></div>
        <p>{locale === "zh" ? "固定观察框架、明确数据窗口，形成可持续复核的时间序列。" : "A consistent observation framework with explicit data windows and reproducible time series."}</p>
      </header>
      {reports.map(report => <MonthlyResearchCard key={report.slug} report={report} locale={locale} />)}
    </section>

    <section className="research-section-block" aria-labelledby="thematic-heading">
      <header className="research-section-heading">
        <div><span>THEMATIC RESEARCH</span><h2 id="thematic-heading">{locale === "zh" ? "专题研究" : "Thematic Research"}</h2></div>
        <p>{locale === "zh" ? "非固定周期的机制、行业结构与长期命题研究。" : "Long-form studies on mechanisms, market structure and long-term industry questions."}</p>
      </header>
      <ThematicResearchList articles={articles} locale={locale} />
    </section>
  </main>;
}
