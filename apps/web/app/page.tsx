import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";
import { localizedMetadata, requestLocale } from "@/lib/seo";
import { prefetchProtocolOverview } from "@/lib/page-prefetch";

export function generateMetadata() {
  return localizedMetadata({
    path: "/",
    zhTitle: "Perp DEX 数据研究：资金费率、OI 与协议收入",
    enTitle: "Perp DEX Data Research: Funding, OI and Protocol Revenue",
    zhDescription: "独立追踪永续合约协议的资金费率、用户 OI、协议收入、价值捕获与链上核验；统一 UTC 日界并明确标注数据来源。",
    enDescription: "Independent perpetual DEX research covering funding, user open interest, protocol revenue, value capture and on-chain verification on a consistent UTC basis.",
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
    alternateName: "永续合约协议数据与研究",
    url: "https://perpdex.io/",
    description: "Independent perpetual DEX data and research covering funding, open interest, value capture and on-chain verification.",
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
