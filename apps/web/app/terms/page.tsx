import { LegalPage, type LegalSection } from "@/components/LegalPage";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/terms", zhTitle: "使用条款", enTitle: "Terms of Use", zhDescription: "perpdex.io 公开网站、只读 API 与数据导出的使用规则。", enDescription: "Terms for using the perpdex.io public site, read-only APIs and data exports." });
}

const sections: LegalSection[] = [
  {
    titleZh: "接受与适用",
    titleEn: "Acceptance and scope",
    paragraphsZh: ["访问或使用 perpdex.io 网站、公开 API 或导出文件，即表示你同意按本条款及研究免责声明使用服务。如果不同意，请停止使用。"],
    paragraphsEn: ["By accessing or using perpdex.io, its public API or exported files, you agree to use the service under these terms and the Research Disclaimer. If you do not agree, stop using the service."],
  },
  {
    titleZh: "允许用途",
    titleEn: "Permitted use",
    paragraphsZh: ["你可以将公开页面、API 和导出数据用于个人研究、内部分析、引用和非破坏性技术验证，但应保留 perpdex.io 及原始数据来源的合理署名，并自行复核关键结果。"],
    paragraphsEn: ["You may use public pages, APIs and exports for personal research, internal analysis, citation and non-disruptive technical verification, provided reasonable attribution to perpdex.io and the original source is retained and material results are independently checked."],
  },
  {
    titleZh: "禁止用途",
    titleEn: "Prohibited use",
    paragraphsZh: ["不得利用服务实施违法行为、绕过访问控制、探测或获取 Secret、凭证或非公开数据、干扰采集与服务、规避合理限速、传播恶意代码，或将研究数据虚假描述为官方结论、投资建议或真实交易结果。"],
    paragraphsEn: ["You may not use the service for unlawful conduct, bypass access controls, seek secrets, credentials or non-public data, disrupt collection or service operation, evade reasonable rate limits, distribute malicious code, or misrepresent research data as an official conclusion, investment advice or actual trading result."],
  },
  {
    titleZh: "API、CSV 与第三方数据",
    titleEn: "API, CSV and third-party data",
    paragraphsZh: ["公开 API 与 CSV 按现状提供，字段、覆盖范围、留存窗口和速率限制可能因研究方法或上游来源变化而调整。第三方数据仍受相应来源的条款、许可和权利约束；本站不授予对第三方商标、文档或数据的额外权利。"],
    paragraphsEn: ["Public APIs and CSV files are provided as-is. Fields, coverage, retention windows and rate limits may change with research methods or upstream sources. Third-party data remains subject to the relevant source terms, licences and rights; this site grants no additional rights in third-party marks, documentation or data."],
  },
  {
    titleZh: "服务变更与可用性",
    titleEn: "Changes and availability",
    paragraphsZh: ["perpdex.io 可以为安全、数据质量、成本、上游变更或维护而暂停、限制、修改或停止部分功能。历史记录可能按页面披露的循环留存策略裁剪。服务不承诺不间断运行，也不承诺永久保存任何公开接口或下载格式。"],
    paragraphsEn: ["perpdex.io may suspend, limit, change or discontinue features for security, data quality, cost, upstream changes or maintenance. Historical records may be pruned under the rolling-retention policies disclosed on the relevant page. The service does not promise uninterrupted operation or permanent preservation of any public endpoint or download format."],
  },
  {
    titleZh: "用户责任",
    titleEn: "User responsibility",
    paragraphsZh: ["你应当自行核实数据、评估风险并遵守所在地法律。任何交易或资金决策均由你独立作出；本站不托管资金、不连接用户钱包，也不代替交易平台进行风控或适当性评估。"],
    paragraphsEn: ["You are responsible for verifying data, assessing risk and complying with applicable law. Any trading or capital decision is yours alone. perpdex.io does not custody funds, connect user wallets or replace venue risk controls or suitability assessment."],
  },
  {
    titleZh: "免责声明与责任限制",
    titleEn: "Disclaimers and liability",
    paragraphsZh: ["研究免责声明构成本条款的一部分。在适用法律允许的最大范围内，perpdex.io 不对因数据错误、延迟、服务中断、第三方来源变化或依赖本站产生的直接或间接损失承担责任。任何不能依法排除的责任不受本条限制。"],
    paragraphsEn: ["The Research Disclaimer forms part of these terms. To the fullest extent permitted by applicable law, perpdex.io is not responsible for direct or indirect loss arising from data errors, delay, interruption, third-party source changes or reliance on the site. Nothing here excludes liability that cannot lawfully be excluded."],
  },
  {
    titleZh: "条款更新",
    titleEn: "Updates",
    paragraphsZh: ["条款发生实质变化时，页面版本和生效日期将更新。继续使用网站代表接受当时有效的版本。"],
    paragraphsEn: ["When these terms materially change, the version and effective date on this page will be updated. Continued use means acceptance of the version then in effect."],
  },
];

export default function TermsPage() {
  return <LegalPage eyebrow="LEGAL · TERMS" titleZh="使用条款" titleEn="Terms of Use" introZh="公开网站、只读 API 与数据导出的基本使用规则。" introEn="The basic rules for use of the public site, read-only APIs and data exports." sections={sections} />;
}
