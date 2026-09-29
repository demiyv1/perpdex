import type { Metadata } from "next";
import { ProtocolOverviewContent } from "@/components/ProtocolOverviewContent";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
  openGraph: {
    type: "website",
    url: "/",
    siteName: "perpdex.io",
    locale: "zh_CN",
    title: "perpdex.io｜永续合约协议数据与研究",
    description: "资金费率、OI、协议收入、价值捕获与链上核验，统一口径、明确来源。",
    images: [{ url: "/opengraph-image.png", width: 1200, height: 630, alt: "perpdex.io · Perpetual DEX Data & Independent Research" }],
  },
};

export default function HomePage() {
  const websiteSchema = {
    "@context": "https://schema.org",
    "@type": "WebSite",
    name: "perpdex.io",
    alternateName: "永续合约协议数据与研究",
    url: "https://perpdex.io/",
    description: "Independent perpetual DEX data and research covering funding, open interest, value capture and on-chain verification.",
    inLanguage: ["zh-CN", "en"],
    sameAs: ["https://x.com/0xkuncai"],
  };

  return <>
    <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(websiteSchema) }} />
    <ProtocolOverviewContent />
  </>;
}
