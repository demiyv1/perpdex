import { ResearchTabs, ThematicResearchList } from "@/components/ResearchCatalog";
import { getResearchArticles } from "@/lib/research";
import { localizedMetadata, requestLocale } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({
    path: "/research/thematic",
    zhTitle: "Perp DEX 专题研究",
    enTitle: "Perp DEX Thematic Research",
    zhDescription: "PerpDEX 关于链上衍生品、RWA、协议机制和全球金融市场结构的专题研究。",
    enDescription: "PerpDEX thematic research on on-chain derivatives, RWA, protocol mechanisms and global financial market structure.",
  });
}

export default async function ThematicResearchPage() {
  const [locale, articles] = await Promise.all([requestLocale(), Promise.resolve(getResearchArticles())]);
  return <main className="research-index">
    <header className="research-index-hero">
      <span>THEMATIC RESEARCH</span>
      <h1>{locale === "zh" ? "专题研究" : "Thematic Research"}</h1>
      <p>{locale === "zh"
        ? "围绕链上衍生品、协议机制、RWA 与全球金融市场结构展开的非固定周期研究。"
        : "Long-form research on on-chain derivatives, protocol mechanisms, RWA and global financial market structure."}</p>
    </header>
    <ResearchTabs active="thematic" locale={locale} />
    <ThematicResearchList articles={articles} locale={locale} />
  </main>;
}
