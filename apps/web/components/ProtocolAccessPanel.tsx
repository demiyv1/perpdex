"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import { dexes, type DexId } from "@/lib/dex";
import { getProtocolPartnerLink } from "@/lib/partner-links";
import { useLanguage } from "./Language";

export function ProtocolAccessPanel({ id }: { id: DexId }) {
  const { pick } = useLanguage();
  const dex = dexes.find(item => item.id === id)!;
  const link = getProtocolPartnerLink(id);

  if (!link) return null;

  return <aside className="protocol-access-panel" aria-label={pick(`${dex.name} 外部入口`, `${dex.name} external access`)}>
    <div className="protocol-access-copy">
      <span className="protocol-access-eyebrow">EXTERNAL ACCESS</span>
      <div>
        <strong>{pick("协议入口与佣金披露", "Protocol access & commission disclosure")}</strong>
        <p>{pick("合作入口不会参与本站的数据排序或研究结论。", "Partner access never affects data ordering or research conclusions.")}</p>
      </div>
    </div>
    <div className="protocol-access-actions">
      <a className="protocol-access-button" href={link.officialUrl} target="_blank" rel="noopener noreferrer">{pick("官方网站", "Official site")} ↗</a>
      <a className="protocol-access-button is-sponsored" href={link.partnerUrl} target="_blank" rel="sponsored nofollow noopener noreferrer"><small>{pick("佣金合作", "COMMISSION")}</small>{pick("合作注册链接", "Partner link")} ↗</a>
      <Link href="/partners">{pick("查看披露与规则", "Disclosure & policy")} →</Link>
    </div>
    <p className="protocol-access-disclosure">{pick(`如果你通过合作链接注册或交易，perpdex.io 可能从平台获得佣金。${link.benefitZh} · 最后核验 ${link.verifiedAt}`, `If you register or trade through the partner link, perpdex.io may receive compensation from the platform. ${link.benefitEn} · Last verified ${link.verifiedAt}`)}</p>
  </aside>;
}
