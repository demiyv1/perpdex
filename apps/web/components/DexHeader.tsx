"use client";
import { LocalizedLink as Link } from "./LocalizedLink";
import type { CSSProperties } from "react";
import { dexes, dexSections, type DexId } from "@/lib/dex";
import { useLanguage } from "./Language";

export function DexHeader({ id, section = "", routeKey = section }: { id: DexId; section?: string; routeKey?: string }) {
  const { pick } = useLanguage();
  const dex = dexes.find(item => item.id === id)!;
  const current = dexSections(id).find(tab => tab.slug === section);
  const variationalHeadings: Record<string, [string, string]> = {
    "": ["Variational 数据、市场与链上研究", "Variational Data, Markets & On-chain Research"],
    treasury: ["Variational 协议金库与日收入参考", "Variational Treasury & Daily Income Reference"],
    markets: ["Variational 市场、OI 与资金费率", "Variational Markets, OI & Funding Rates"],
    "swap-costs": ["Variational Swap 模拟执行成本", "Variational Swap Estimated Execution Cost"],
    listings: ["Variational 新资产与上市追踪", "Variational New Markets & Listing Tracker"],
    settlements: ["Variational Settlement Pools 结算账本", "Variational Settlement Pools Ledger"],
    onchain: ["Variational 链上核验数据", "Variational On-chain Verification"],
    "onchain/olp": ["Variational OLP 资金核验", "Variational OLP Capital Verification"],
    "onchain/exposure": ["Variational 推定 OLP 敞口与 OI 失衡", "Variational Implied OLP Exposure & OI Imbalance"],
    "data-health": ["Variational 数据质量与采集状态", "Variational Data Quality & Collection Status"],
  };
  const heading = id === "variational"
    ? variationalHeadings[routeKey] ?? [dex.name, dex.name]
    : section && current
      ? [`${dex.name} ${current.zh}`, `${dex.name} ${current.en}`]
      : [`${dex.name} 回购数据`, `${dex.name} Buyback Data`];
  return <div className="dex-header" style={{ "--dex-accent": dex.color } as CSSProperties}>
    <div className="dex-breadcrumb"><Link href="/">{pick("协议总览", "Protocol overview")}</Link><span>/</span><span>{dex.name}</span></div>
    <div className="dex-title"><span className="dex-avatar">{dex.mark}</span><div><h1>{pick(heading[0], heading[1])}</h1><p>{pick(dex.scopeZh, dex.scopeEn)}</p></div></div>
    <nav className="dex-tabs" aria-label={pick(`${dex.name} 板块`, `${dex.name} sections`)}>{dexSections(id).map(tab => <Link key={tab.slug} href={`/dex/${id}${tab.slug ? `/${tab.slug}` : ""}`} aria-current={section === tab.slug ? "page" : undefined}>{pick(tab.zh, tab.en)}</Link>)}</nav>
  </div>;
}
