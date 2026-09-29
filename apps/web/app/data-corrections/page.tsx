import { LegalPage, type LegalSection } from "@/components/LegalPage";

export const metadata = { title: "数据纠错 · Data Corrections" };

const sections: LegalSection[] = [
  {
    titleZh: "可以报告的问题",
    titleEn: "What you can report",
    paragraphsZh: ["欢迎报告数据缺失、重复记录、计算口径错误、地址标签错误、时间戳异常、来源链接失效、中文或英文表述可能误导等问题。"],
    paragraphsEn: ["You can report missing data, duplicate records, calculation-definition errors, incorrect address labels, timestamp anomalies, broken source links, or Chinese or English wording that may mislead."],
  },
  {
    titleZh: "建议提供的信息",
    titleEn: "Helpful information",
    paragraphsZh: ["请尽量提供页面 URL、指标或字段名称、观察时间、预期结果以及可以公开核验的交易哈希、区块号或官方来源。请勿发送私钥、助记词、API Secret、登录 Cookie 或身份证件。"],
    paragraphsEn: ["Where possible, include the page URL, metric or field, observation time, expected result and a publicly verifiable transaction hash, block number or official source. Never send private keys, seed phrases, API secrets, login cookies or identity documents."],
  },
  {
    titleZh: "处理原则",
    titleEn: "Correction process",
    paragraphsZh: ["报告会先核对公开证据和当前计算版本。需要修正历史研究数据时，系统优先追加更正记录或新计算版本，而不是静默覆盖原始证据。无法验证的争议会保持未确认状态。"],
    paragraphsEn: ["Reports are checked against public evidence and the active calculation version. When historical research data needs correction, the system prefers an appended correction or new calculation version over silently overwriting original evidence. Disputes that cannot be verified remain unconfirmed."],
  },
  {
    titleZh: "联系渠道",
    titleEn: "Contact channel",
    paragraphsZh: ["当前数据纠错与一般联系统一通过 Telegram @demiyv1。Telegram 是第三方服务，发送消息时也适用 Telegram 自身的隐私政策和使用条款。"],
    paragraphsEn: ["Data corrections and general contact currently use Telegram @demiyv1. Telegram is a third-party service, and messages are also subject to Telegram's own privacy policy and terms."],
  },
];

export default function DataCorrectionsPage() {
  return <LegalPage eyebrow="DATA GOVERNANCE · CORRECTIONS" titleZh="数据纠错与联系" titleEn="Data Corrections & Contact" introZh="提供可复现证据，帮助改进数据、标签和研究口径。" introEn="Provide reproducible evidence to improve data, labels and research definitions." sections={sections} />;
}
