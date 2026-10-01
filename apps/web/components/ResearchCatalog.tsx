import { LocalizedLink as Link } from "@/components/LocalizedLink";
import type { SeoLocale } from "@/lib/seo";
import { formatResearchDate, type ResearchArticle } from "@/lib/research";
import type { MonthlyResearchReport } from "@/lib/monthly-research";

export type ResearchView = "all" | "monthly" | "thematic";
type ResearchCatalogItem =
  | { type: "monthly"; published: string; key: string; report: MonthlyResearchReport }
  | { type: "thematic"; published: string; key: string; article: ResearchArticle };

export function ResearchTabs({ active, locale }: { active: ResearchView; locale: SeoLocale }) {
  const tabs = [
    { id: "all" as const, href: "/research", zh: "全部", en: "All" },
    { id: "monthly" as const, href: "/research/monthly", zh: "月度报告", en: "Monthly Research" },
    { id: "thematic" as const, href: "/research/thematic", zh: "专题研究", en: "Thematic Research" },
  ];
  return <nav className="research-category-tabs" aria-label={locale === "zh" ? "研究分类" : "Research categories"}>
    {tabs.map(tab => <Link key={tab.id} href={tab.href} aria-current={active === tab.id ? "page" : undefined}>
      {locale === "zh" ? tab.zh : tab.en}
    </Link>)}
  </nav>;
}

export function MonthlyResearchCard({ report, locale }: { report: MonthlyResearchReport; locale: SeoLocale }) {
  return <Link className="monthly-research-card" href={report.href}>
    <div className="monthly-card-topline">
      <span>MONTHLY RESEARCH · {report.monthCode} {report.year}</span>
      <strong>{locale === "zh" ? "已发布" : "Published"}</strong>
    </div>
    <div className="monthly-card-copy">
      <div>
        <h2>{report.title}</h2>
        <p>{report.description}</p>
      </div>
      <span className="monthly-card-language">{locale === "zh" ? "中文报告" : "Chinese-language report"}</span>
    </div>
    <div className="monthly-card-kpis">
      {report.kpis.map(kpi => <div key={kpi.enLabel}><strong>{kpi.value}</strong><span>{locale === "zh" ? kpi.zhLabel : kpi.enLabel}</span></div>)}
    </div>
    <footer className="monthly-card-footer">
      <div><span className="research-status warning">{report.coverageStatus}</span><span className="research-status pass">DATA VALIDATION {report.validationStatus}</span></div>
      <div><time dateTime={report.published}>{report.published} UTC</time><strong>{locale === "zh" ? "阅读全文" : "Read report"} →</strong></div>
    </footer>
  </Link>;
}

export function ThematicResearchCard({ article, locale }: { article: ResearchArticle; locale: SeoLocale }) {
  return <Link className="research-list-item" href={`/research/${article.slug}`}>
      <div className="research-list-copy">
        <div className="research-tags"><span>THEMATIC RESEARCH</span>{article.tags.map(tag => <span key={tag}>{tag}</span>)}</div>
        <h2>{article.title}</h2>
        <p>{article.description}</p>
        <div className="research-list-meta">
          <time dateTime={article.published}>{formatResearchDate(article.published, locale)}</time>
          <span aria-hidden="true">·</span>
          <span>{article.author}</span>
        </div>
      </div>
      <span className="research-list-arrow" aria-hidden="true">↗</span>
    </Link>;
}

export function ThematicResearchList({ articles, locale }: { articles: ResearchArticle[]; locale: SeoLocale }) {
  return <section className="research-list" aria-label={locale === "zh" ? "专题研究文章" : "Thematic research articles"}>
    {articles.map(article => <ThematicResearchCard key={article.slug} article={article} locale={locale} />)}
  </section>;
}

export function AllResearchList({ reports, articles, locale }: { reports: MonthlyResearchReport[]; articles: ResearchArticle[]; locale: SeoLocale }) {
  const items: ResearchCatalogItem[] = [
    ...reports.map(report => ({ type: "monthly" as const, published: report.published, key: `monthly-${report.slug}`, report })),
    ...articles.map(article => ({ type: "thematic" as const, published: article.published, key: `thematic-${article.slug}`, article })),
  ].sort((a, b) => b.published.localeCompare(a.published));

  return <section className="research-all-list" aria-label={locale === "zh" ? "全部研究内容" : "All research content"}>
    {items.map(item => item.type === "monthly"
      ? <MonthlyResearchCard key={item.key} report={item.report} locale={locale} />
      : <ThematicResearchCard key={item.key} article={item.article} locale={locale} />)}
  </section>;
}
