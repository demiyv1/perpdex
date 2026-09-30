import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { LocalizedLink as Link } from "@/components/LocalizedLink";
import { formatResearchDate, getResearchArticles, getResearchAuthor } from "@/lib/research";
import { requestLocale, socialPreviewImage } from "@/lib/seo";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");
type Props = { params: Promise<{ author: string }> };

export const dynamicParams = false;

export function generateStaticParams() {
  return [...new Set(getResearchArticles().map(article => article.author))].map(author => ({ author }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { author: id } = await params;
  const [author, locale] = await Promise.all([Promise.resolve(getResearchAuthor(id)), requestLocale()]);
  if (!author) return {};
  const description = locale === "zh" ? author.bioZh : author.bioEn;
  const canonical = `${siteUrl}${locale === "en" ? "/en" : ""}/author/${author.id}`;
  return {
    title: `${author.name} · ${locale === "zh" ? "独立研究者" : "Independent Researcher"}`,
    description,
    alternates: {
      canonical,
      languages: {
        "zh-CN": `${siteUrl}/author/${author.id}`,
        en: `${siteUrl}/en/author/${author.id}`,
        "x-default": `${siteUrl}/author/${author.id}`,
      },
    },
    openGraph: { type: "profile", url: canonical, siteName: "perpdex.io", title: author.name, description, images: [socialPreviewImage] },
    twitter: { card: "summary_large_image", title: author.name, description, creator: "@0xkuncai", images: [socialPreviewImage] },
  };
}

export default async function AuthorPage({ params }: Props) {
  const [{ author: id }, locale] = await Promise.all([params, requestLocale()]);
  const author = getResearchAuthor(id);
  if (!author) notFound();
  const articles = getResearchArticles().filter(article => article.author === author.id);
  const authorUrl = `${siteUrl}/author/${author.id}`;
  const profileSchema = {
    "@context": "https://schema.org",
    "@type": "ProfilePage",
    mainEntity: { "@type": "Person", name: author.name, url: authorUrl, sameAs: [author.x] },
  };

  return <main className="research-author-page">
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(profileSchema).replace(/</g, "\\u003c") }} />
    <header className="research-author-hero">
      <span>AUTHOR · INDEPENDENT RESEARCH</span>
      <h1>{author.name}</h1>
      <p>{locale === "zh" ? author.bioZh : author.bioEn}</p>
      <div className="research-author-focus"><strong>{locale === "zh" ? "研究方向" : "Research focus"}</strong>{author.focus.map(item => <span key={item}>{item}</span>)}</div>
      <a href={author.x} target="_blank" rel="noopener noreferrer">X · @{author.name} ↗</a>
    </header>
    <section className="research-author-articles">
      <h2>{locale === "zh" ? "已发布研究" : "Published research"}</h2>
      {articles.map(article => <Link href={`/research/${article.slug}`} key={article.slug}>
        <div><time dateTime={article.published}>{formatResearchDate(article.published, locale)}</time><h3>{article.title}</h3><p>{article.description}</p></div><span aria-hidden="true">↗</span>
      </Link>)}
    </section>
  </main>;
}
