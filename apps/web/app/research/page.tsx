import { LocalizedLink as Link } from "@/components/LocalizedLink";
import { formatResearchDate, getResearchArticles } from "@/lib/research";
import { localizedMetadata, requestLocale } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({
    path: "/research",
    zhTitle: "独立研究",
    enTitle: "Research",
    zhDescription: "perpdex.io 关于链上衍生品、RWA 市场、协议经济与全球金融市场结构的独立研究。",
    enDescription: "Independent perpdex.io research on onchain derivatives, RWA markets, protocol economics and global market structure.",
  });
}

export default async function ResearchIndexPage() {
  const [locale, articles] = await Promise.all([requestLocale(), Promise.resolve(getResearchArticles())]);
  return <main className="research-index">
    <header className="research-index-hero">
      <span>PERP DEX · RESEARCH</span>
      <h1>{locale === "zh" ? "独立研究" : "Research"}</h1>
      <p>{locale === "zh"
        ? "独立研究、行业观察，以及关于链上衍生品和全球金融市场结构的长期思考。"
        : "Independent research, industry observations and long-term thinking on onchain derivatives and global market structure."}</p>
    </header>

    <section className="research-list" aria-label={locale === "zh" ? "研究文章" : "Research articles"}>
      {articles.map(article => <Link className="research-list-item" href={`/research/${article.slug}`} key={article.slug}>
        <div className="research-list-copy">
          <div className="research-tags">{article.tags.map(tag => <span key={tag}>{tag}</span>)}</div>
          <h2>{article.title}</h2>
          <p>{article.description}</p>
          <div className="research-list-meta">
            <time dateTime={article.published}>{formatResearchDate(article.published, locale)}</time>
            <span aria-hidden="true">·</span>
            <span>{article.author}</span>
          </div>
        </div>
        <span className="research-list-arrow" aria-hidden="true">↗</span>
      </Link>)}
    </section>
  </main>;
}
