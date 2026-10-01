import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { VariationalSep2026Report } from "@/components/VariationalSep2026Report";
import { getMonthlyResearchReport, getMonthlyResearchReports } from "@/lib/monthly-research";
import { requestLocale } from "@/lib/seo";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");
type Props = { params: Promise<{ slug: string }> };

export const dynamicParams = false;

export function generateStaticParams() {
  return getMonthlyResearchReports().map(report => ({ slug: report.slug }));
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const report = getMonthlyResearchReport(slug);
  if (!report) return {};
  const canonical = `${siteUrl}${report.href}`;
  const description = "9月下旬持仓扩张快于成交增长，Swap成交与持仓出现结构分化。PerpDEX 对 Variational 2026年9月数据进行结构化观察与验证。";
  const socialDescription = "9月下旬持仓扩张快于成交增长，Swap成交与持仓出现结构分化。";
  const socialImage = `${siteUrl}${report.socialImage}`;
  return {
    title: { absolute: `${report.title} | PerpDEX Research` },
    description,
    authors: [{ name: "PerpDEX Research", url: `${siteUrl}/research` }],
    alternates: {
      canonical,
      languages: { "zh-CN": canonical, "x-default": canonical },
    },
    robots: { index: true, follow: true },
    openGraph: {
      type: "article",
      url: canonical,
      siteName: "perpdex.io",
      locale: "zh_CN",
      title: report.title,
      description: socialDescription,
      publishedTime: `${report.published}T00:00:00.000Z`,
      modifiedTime: `${report.updated}T00:00:00.000Z`,
      authors: [`${siteUrl}/research`],
      tags: ["Variational", "Perp DEX", "Swap", "Open Interest", "TVL"],
      images: [{ url: socialImage, width: 1200, height: 630, alt: report.title }],
    },
    twitter: {
      card: "summary_large_image",
      title: report.title,
      description: socialDescription,
      images: [socialImage],
    },
  };
}

export default async function MonthlyReportPage({ params }: Props) {
  const [{ slug }, locale] = await Promise.all([params, requestLocale()]);
  const report = getMonthlyResearchReport(slug);
  if (!report) notFound();
  const canonical = `${siteUrl}${report.href}`;
  const reportSchema = {
    "@context": "https://schema.org",
    "@type": "Report",
    headline: report.title,
    description: "Variational 2026年9月中下旬市场结构、TVL、Swap、OI、市场集中度与金库余额的独立数据观察。",
    datePublished: report.published,
    dateModified: report.updated,
    inLanguage: report.language,
    mainEntityOfPage: canonical,
    url: canonical,
    author: { "@type": "Organization", name: "PerpDEX", url: siteUrl },
    publisher: { "@type": "Organization", name: "PerpDEX", url: siteUrl },
  };
  const breadcrumbSchema = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      { "@type": "ListItem", position: 1, name: "首页", item: siteUrl },
      { "@type": "ListItem", position: 2, name: "独立研究", item: `${siteUrl}/research` },
      { "@type": "ListItem", position: 3, name: "月度报告", item: `${siteUrl}/research/monthly` },
      { "@type": "ListItem", position: 4, name: report.title, item: canonical },
    ],
  };
  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(reportSchema).replace(/</g, "\\u003c") }} />
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(breadcrumbSchema).replace(/</g, "\\u003c") }} />
    <VariationalSep2026Report report={report} locale={locale} />
  </>;
}
