import { AllResearchList, ResearchTabs } from "@/components/ResearchCatalog";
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

    <section className="research-section-block" aria-labelledby="all-research-heading">
      <header className="research-section-heading">
        <div><span>RESEARCH ARCHIVE</span><h2 id="all-research-heading">{locale === "zh" ? "全部研究" : "All Research"}</h2></div>
        <p>{locale === "zh" ? "月度报告与专题研究按发布日期统一排序。" : "Monthly reports and thematic research, ordered by publication date."}</p>
      </header>
      <AllResearchList reports={reports} articles={articles} locale={locale} />
    </section>
  </main>;
}
