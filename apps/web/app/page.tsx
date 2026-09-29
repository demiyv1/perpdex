import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";
import { localizedMetadata, requestLocale } from "@/lib/seo";
import { prefetchProtocolOverview } from "@/lib/page-prefetch";

export function generateMetadata() {
  return localizedMetadata({
    path: "/",
    zhTitle: "Perp DEX 数据与 Variational 研究｜perpdex.io",
    enTitle: "Perp DEX Data & Variational Research | perpdex.io",
    zhDescription: "独立追踪 Variational 市场、资金与融资费率、Long/Short OI、Swap 交易时段、OLP 链上核验及 Perp DEX 价值捕获。",
    enDescription: "Independent Perp DEX research focused on Variational markets, funding and financing rates, Long/Short OI, Swap trading hours, OLP verification and value capture.",
    absoluteTitle: true,
  });
}

export default async function HomePage() {
  const [locale, initialData] = await Promise.all([
    requestLocale(),
    prefetchProtocolOverview(),
  ]);
  const websiteSchema = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: "perpdex.io",
    alternateName: "Perp DEX Data & Research",
    url: "https://perpdex.io/",
    description: "Independent Perp DEX data and research focused on Variational markets, funding and financing rates, open interest, value capture and on-chain verification.",
    inLanguage: ["zh-CN", "en"],
    sameAs: ["https://x.com/0xkuncai"],
    creator: {
      "@type": "Person",
      name: "0xkuncai",
      url: "https://x.com/0xkuncai",
    },
  };

  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(websiteSchema) }} />
    <ProtocolOverviewContent key={locale} initialData={initialData} />
  </>;
}
