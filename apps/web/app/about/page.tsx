import { LegalPage, type LegalSection } from "@/components/LegalPage";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({
    path: "/about",
    zhTitle: "关于本站：永续合约协议数据与研究",
    enTitle: "About: Perpetual DEX Data & Research",
    zhDescription: "了解 perpdex.io 的研究范围、作者、数据原则、更新方式和纠错渠道。",
    enDescription: "Learn about perpdex.io, its author, research scope, data principles, update process and correction channel.",
  });
}

const sections: LegalSection[] = [
  {
    titleZh: "我们研究什么",
    titleEn: "What we research",
    paragraphsZh: ["perpdex.io 是面向永续合约与链上衍生品协议的独立数据研究网站。本站把不同协议的公开市场数据、资金费率、未平仓合约、协议收入、价值捕获和可核验链上证据放入统一 UTC 与来源分级框架，帮助读者理解指标，而不是提供交易信号。"],
    paragraphsEn: ["perpdex.io is an independent data-research site for perpetual futures and on-chain derivatives protocols. It places public market data, funding, open interest, protocol revenue, value capture and verifiable on-chain evidence into a common UTC and provenance framework to explain metrics—not to provide trading signals."],
  },
  {
    titleZh: "作者与独立性",
    titleEn: "Author and independence",
    paragraphsZh: ["本站由独立研究者 0xkuncai 维护。perpdex.io 与页面所列协议没有隶属关系；第三方名称和商标归各自权利人所有。若未来启用佣金合作，关系会在链接附近直接披露，并与研究排序和数据口径分离。"],
    paragraphsEn: ["The site is maintained by independent researcher 0xkuncai. perpdex.io is not affiliated with the protocols shown, and third-party names and marks belong to their owners. Any future commission relationship will be disclosed beside the relevant link and kept separate from research ordering and data definitions."],
  },
  {
    titleZh: "证据优先",
    titleEn: "Evidence first",
    paragraphsZh: ["每项指标尽量保留来源时间、获取时间、计算版本、完整性和 N/A 原因。本站区分官方数据、链上核验、推导计算与实验研究；缺少足够证据时保留未知或部分状态，不以零值或确定性结论代替缺失数据。"],
    paragraphsEn: ["Metrics preserve source time, retrieval time, calculation version, completeness and N/A reasons wherever possible. The site separates official data, on-chain verification, derived calculations and experimental research. Missing evidence remains unknown or partial rather than being replaced with zero or a definitive claim."],
  },
  {
    titleZh: "更新与纠错",
    titleEn: "Updates and corrections",
    paragraphsZh: ["市场、链上和日快照数据按页面标注的频率由服务器任务更新。研究方法会随来源变化而版本化。发现数据、标签、来源或文字问题时，可通过数据纠错页面、Telegram @demiyv1 或 X @0xkuncai 联系。"],
    paragraphsEn: ["Server jobs update market, on-chain and daily-snapshot data at the cadence shown on each page. Methodology is versioned as sources change. Report data, label, source or wording issues through the Data Corrections page, Telegram @demiyv1 or X @0xkuncai."],
  },
];

export default function AboutPage() {
  return <LegalPage eyebrow="ABOUT · INDEPENDENT RESEARCH" titleZh="关于 perpdex.io" titleEn="About perpdex.io" introZh="以可验证来源和清晰口径整理永续合约协议数据。" introEn="Perpetual DEX data organized around verifiable sources and explicit definitions." sections={sections} />;
}
