import { LegalPage, type LegalSection } from "@/components/LegalPage";
import { hasActivePartnerLinks } from "@/lib/partner-links";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/partners", zhTitle: "合作链接与佣金披露", enTitle: "Partner Links & Commission Disclosure", zhDescription: "perpdex.io 的合作链接、佣金关系、研究独立性与外部平台访问规则。", enDescription: "Partner links, compensation, research independence and external venue access on perpdex.io.", noindex: !hasActivePartnerLinks });
}

const sections: LegalSection[] = [
  {
    titleZh: "当前状态",
    titleEn: "Current status",
    paragraphsZh: ["本地 Demo 当前没有启用任何真实佣金、返佣或开户链接。协议页面中的入口仅用于确认未来布局；标记为“待配置”的控件不会跳转，也不会记录点击。"],
    paragraphsEn: ["No live commission, rebate or registration link is enabled in this local demo. Access controls marked “Pending” exist only to preview the future layout; they do not navigate or record clicks."],
  },
  {
    titleZh: "佣金关系披露",
    titleEn: "Commission relationship disclosure",
    paragraphsZh: ["如果未来用户通过合作链接注册或交易，perpdex.io 可能从相应平台获得佣金。每个已启用链接都会在按钮旁直接标注“佣金合作”，并说明用户是否获得手续费优惠、规则来源和最后核验日期；不会只把关系隐藏在本页面。", "只有在平台条款能够核验用户确实获得优惠时，本站才会使用“返佣”或具体比例表述。佣金比例、资格与优惠可能变化，以平台实时条款为准。"],
    paragraphsEn: ["If a user later registers or trades through a partner link, perpdex.io may receive compensation from that platform. Every active link will carry an adjacent “Commission” label together with any user benefit, source terms and last verification date; the relationship will not be disclosed only on this page.", "The site will describe a link as a rebate or state a percentage only when the user benefit can be verified from current platform terms. Compensation, eligibility and benefits may change and remain subject to the platform's terms."],
  },
  {
    titleZh: "研究与商业关系分离",
    titleEn: "Separation from research",
    paragraphsZh: ["是否存在佣金关系不会决定协议是否被收录、页面排序、数据口径、状态标签或研究结论。无合作关系的平台仍可按同一方法展示；合作入口不会嵌入排名、收益结论或异常状态中。"],
    paragraphsEn: ["A commission relationship does not determine protocol coverage, page ordering, data definitions, status labels or research conclusions. Platforms without a commercial relationship may still be covered under the same methodology, and partner links will not be embedded in rankings, performance conclusions or anomaly states."],
  },
  {
    titleZh: "第三方平台与用户责任",
    titleEn: "Third-party venues and user responsibility",
    paragraphsZh: ["外部链接不构成平台背书、投资建议、交易推荐或适合性判断。用户应自行核查平台资质、服务地区、KYC、费用、提现、清算与风险规则。perpdex.io 不接收存款、不托管资金、不连接用户钱包，也不处理第三方账户问题。"],
    paragraphsEn: ["An external link is not an endorsement, investment advice, trading recommendation or suitability assessment. Users must independently review venue eligibility, jurisdiction, KYC, fees, withdrawals, liquidation and risk terms. perpdex.io accepts no deposits, holds no funds, connects no user wallets and cannot resolve third-party account issues."],
  },
  {
    titleZh: "链接安全与隐私",
    titleEn: "Link security and privacy",
    paragraphsZh: ["实际启用时只会使用预先登记并人工核验的目标域名，付费或佣金链接会使用 sponsored/no-follow 标记。离开本站后适用第三方自己的隐私政策与条款。若将来记录聚合点击数据，隐私政策会在采集前同步更新。"],
    paragraphsEn: ["When activated, links will be restricted to pre-registered, manually verified destination domains, and paid or commission links will use sponsored/no-follow attributes. The third party's own privacy notice and terms apply after leaving this site. If aggregate click measurement is introduced, the Privacy Notice will be updated before collection begins."],
  },
];

export default function PartnersPage() {
  return <LegalPage
    eyebrow="LEGAL · COMMISSION DISCLOSURE"
    titleZh="合作链接与佣金披露"
    titleEn="Partner Links & Commission Disclosure"
    introZh="说明未来协议入口、佣金关系与研究独立性之间的边界。当前本地 Demo 未启用任何真实合作链接。"
    introEn="How future protocol-access links, compensation and research independence will remain separated. No live partner links are enabled in this local demo."
    sections={sections}
  />;
}
