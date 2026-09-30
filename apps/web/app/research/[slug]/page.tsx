import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LocalizedLink as Link } from "@/components/LocalizedLink";
import {
  formatResearchDate,
  getResearchArticle,
  getResearchArticles,
  getResearchHeadings,
  renderResearchMarkdown,
} from "@/lib/research";
import { requestLocale, socialPreviewImage } from "@/lib/seo";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;

export function generateStaticParams() {
  return getResearchArticles().map(article => ({ slug: article.slug }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const article = getResearchArticle(slug);
  if (!article) return {};
  const canonical = article.canonical ?? `${siteUrl}/research/${article.slug}`;
  return {
    title: article.title,
    description: article.description,
    authors: [{ name: article.author, url: `${siteUrl}/author/${article.author}` }],
    alternates: { canonical, languages: { "zh-CN": canonical, "x-default": canonical } },
    openGraph: {
      type: "article",
      url: canonical,
      siteName: "perpdex.io",
      locale: "zh_CN",
      title: article.title,
      description: article.description,
      publishedTime: `${article.published}T00:00:00.000Z`,
      modifiedTime: `${article.updated}T00:00:00.000Z`,
      authors: [`${siteUrl}/author/${article.author}`],
      tags: article.tags,
      images: [{ url: article.cover ?? socialPreviewImage, width: 1200, height: 630, alt: article.title }],
    },
    twitter: {
      card: "summary_large_image",
      title: article.title,
      description: article.description,
      creator: "@0xkuncai",
      images: [article.cover ?? socialPreviewImage],
    },
  };
}

export default async function ResearchArticlePage({ params }: Props) {
  const [{ slug }, locale] = await Promise.all([params, requestLocale()]);
  const article = getResearchArticle(slug);
  if (!article) notFound();
  const canonical = article.canonical ?? `${siteUrl}/research/${article.slug}`;
  const headings = getResearchHeadings(article.body);
  const articleSchema = {
    "@context": "https://schema.org",
    "@type": "Article",
    headline: article.title,
    description: article.description,
    datePublished: article.published,
    dateModified: article.updated,
    mainEntityOfPage: canonical,
    inLanguage: article.language,
    author: {
      "@type": "Person",
      name: article.author,
      url: `${siteUrl}/author/${article.author}`,
      sameAs: ["https://x.com/0xkuncai"],
    },
    publisher: {
      "@type": "Organization",
      name: "perpdex.io",
      url: siteUrl,
    },
  };

  return <main className="research-article-page">
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(articleSchema).replace(/</g, "\\u003c") }} />
    <nav className="research-breadcrumb" aria-label={locale === "zh" ? "面包屑" : "Breadcrumb"}>
      <Link href="/research">{locale === "zh" ? "独立研究" : "Research"}</Link><span>/</span><span>{article.title}</span>
    </nav>
    <header className="research-article-hero">
      <div className="research-tags">{article.tags.map(tag => <span key={tag}>{tag}</span>)}</div>
      <h1>{article.title}</h1>
      <p>{article.description}</p>
      <div className="research-article-meta">
        <span>{locale === "zh" ? "作者" : "By"} <Link href={`/author/${article.author}`}>{article.author}</Link></span>
        <span>{locale === "zh" ? "发布" : "Published"} <time dateTime={article.published}>{formatResearchDate(article.published, locale)}</time></span>
        <span>{locale === "zh" ? "更新" : "Updated"} <time dateTime={article.updated}>{formatResearchDate(article.updated, locale)}</time></span>
      </div>
    </header>

    <div className="research-article-layout">
      <article className="research-copy">{renderResearchMarkdown(article.body)}</article>
      <aside className="research-toc" aria-label={locale === "zh" ? "文章目录" : "Contents"}>
        <strong>{locale === "zh" ? "目录" : "Contents"}</strong>
        {headings.map((heading, index) => <a href={`#${heading.id}`} key={heading.id}><span>{String(index + 1).padStart(2, "0")}</span>{heading.title}</a>)}
      </aside>
    </div>
  </main>;
}
