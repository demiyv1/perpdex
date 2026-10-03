import { LegalPage, type LegalSection } from "@/components/LegalPage";
import { localizedMetadata } from "@/lib/seo";

export function generateMetadata() {
  return localizedMetadata({ path: "/disclaimer", zhTitle: "研究免责声明", enTitle: "Research Disclaimer", zhDescription: "perpdex.io 的研究、模拟、链上推导、数据时效与责任边界。", enDescription: "Limits for perpdex.io research, simulations, on-chain inferences, data timeliness and responsibility." });
}

const sections: LegalSection[] = [
  {
    titleZh: "仅供研究与信息展示",
    titleEn: "Research and information only",
    paragraphsZh: ["perpdex.io 提供独立的数据研究、可视化和方法实验，不构成投资、交易、法律、税务、会计或其他专业建议，也不构成任何证券、代币、衍生品或服务的要约、招揽、推荐、评级或背书。请勿将本站作为任何决策的唯一依据。"],
    paragraphsEn: ["perpdex.io provides independent data research, visualizations and methodology experiments. Nothing on this site is investment, trading, legal, tax, accounting or other professional advice, or an offer, solicitation, recommendation, rating or endorsement of any security, token, derivative or service. Do not use this site as the sole basis for any decision."],
  },
  {
    titleZh: "数字资产与衍生品风险",
    titleEn: "Digital-asset and derivatives risk",
    paragraphsZh: ["数字资产和衍生品具有高度波动、杠杆、流动性、技术、监管及交易对手风险，可能导致部分或全部本金损失。历史数据、模拟结果、年化指标、费率比较或相关性不代表未来表现，也不保证任何策略可执行或盈利。"],
    paragraphsEn: ["Digital assets and derivatives involve substantial volatility, leverage, liquidity, technology, regulatory and counterparty risks and may result in partial or total loss. Historical data, simulations, annualized metrics, rate comparisons and correlations do not predict future performance or guarantee that any strategy is executable or profitable."],
  },
  {
    titleZh: "数据时效、完整性与修正",
    titleEn: "Data timeliness, completeness and corrections",
    paragraphsZh: ["数据来自公开 API、公开网页、区块链、第三方文档及本站推导计算。数据可能延迟、缺失、重复、被上游修正、受快照时间影响或与数据提供方口径不同。页面上的来源标签只描述数据来源，不代表来源方认可或验证本站的处理和结论。", "本站会尽力保留时间、来源、验证状态及 N/A 原因，但不保证数据持续可用、实时、无误或适用于特定用途。"],
    paragraphsEn: ["Data comes from public APIs, public web pages, blockchains, third-party documentation and perpdex.io derivations. It may be delayed, missing, duplicated, corrected upstream, affected by snapshot timing or differ from a provider's definitions. A source label identifies provenance only; it does not mean that the source provider endorses or validates perpdex.io processing or conclusions.", "perpdex.io aims to preserve timestamps, provenance, validation status and N/A reasons, but does not guarantee continuous availability, real-time delivery, accuracy or fitness for a particular purpose."],
  },
  {
    titleZh: "模拟、实验与反事实规则",
    titleEn: "Simulation, experiments and counterfactual rules",
    paragraphsZh: ["长期成本对照及其他实验结果没有发生真实交易。指示性报价不等于可执行报价；模拟成交不包含所有真实市场限制。‘反事实永不清算’仅是研究记账规则，真实平台可能发生强平、追加保证金、限仓、停牌、拒单、滑点扩大或规则变更。"],
    paragraphsEn: ["The long-hold cost study and other experiments do not place real trades. Indicative quotes are not executable quotes, and simulated fills cannot capture every real-market constraint. ‘Counterfactual no-liquidation accounting’ is a research convention only; real venues may liquidate positions, demand additional margin, impose limits, halt markets, reject orders, experience wider slippage or change their rules."],
  },
  {
    titleZh: "链上推导的限制",
    titleEn: "Limits of on-chain inference",
    paragraphsZh: ["链上地址、Pool、转账和余额只能证明公开账本上发生的相应事实。用户侧结算地址代表 User ↔ OLP Pool 中非 OLP 的一侧，但不一定是用户连接钱包 EOA，也不能确认现实身份；外部流入或净注资不等于已确认用户充值、团队注资、利润或收入；资金流代理不等于已确认的开仓或平仓；Pool 余额不等于 OLP 权益；推定 OLP 敞口不等于实际外部对冲；金库余额与推定敞口之比不等于偿付能力或资本充足率。"],
    paragraphsEn: ["On-chain addresses, pools, transfers and balances establish only the corresponding public-ledger facts. A user-side settlement address represents the non-OLP side of a User ↔ OLP Pool, but may differ from the user's connected wallet EOA and does not establish real-world identity. External inflow or net contribution is not verified user funding, team funding, profit or revenue; a flow proxy is not a confirmed opening or closing position; a pool balance is not OLP equity; implied OLP exposure is not an observed external hedge; and a vault-to-implied-exposure ratio is not solvency or capital adequacy."],
  },
  {
    titleZh: "独立性与第三方权利",
    titleEn: "Independence and third-party rights",
    paragraphsZh: ["perpdex.io 是独立研究网站，与页面所列协议、交易平台、数据提供方或品牌均无隶属、代理或合作关系，除非页面另有明确说明。未来如启用佣金或合作链接，相关经济关系会在链接附近明确披露，并且不会影响数据口径、页面排序或研究结论。第三方名称、标志和商标归各自权利人所有。外部链接和第三方内容由其运营方负责。"],
    paragraphsEn: ["perpdex.io is an independent research website and is not affiliated with, acting for or partnered with any protocol, venue, data provider or brand shown unless expressly stated. If a commission or partner link is enabled in the future, the economic relationship will be disclosed beside that link and will not affect data definitions, page ordering or research conclusions. Third-party names, logos and marks belong to their respective owners. External links and third-party content remain the responsibility of their operators."],
  },
  {
    titleZh: "责任限制",
    titleEn: "Limitation of responsibility",
    paragraphsZh: ["在适用法律允许的最大范围内，perpdex.io 按现状提供服务，不对准确性、完整性、可用性、及时性、适销性或特定用途适用性作明示或默示保证。因使用、无法使用或依赖本站数据而产生的交易损失、机会损失、间接损失或其他后果由使用者自行承担。"],
    paragraphsEn: ["To the fullest extent permitted by applicable law, perpdex.io is provided as-is without express or implied warranties of accuracy, completeness, availability, timeliness, merchantability or fitness for a particular purpose. Users remain responsible for trading losses, lost opportunities, indirect loss or other consequences arising from use of, inability to use or reliance on the site."],
  },
];

export default function DisclaimerPage() {
  return <LegalPage eyebrow="LEGAL · RESEARCH DISCLAIMER" titleZh="研究免责声明" titleEn="Research Disclaimer" introZh="阅读任何指标、图表、实验结果或导出数据前，请先了解本网站的使用边界。" introEn="Review these limitations before using any metric, chart, experiment result or exported data." sections={sections} />;
}
