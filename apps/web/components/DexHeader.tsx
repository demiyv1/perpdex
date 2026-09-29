"use client";
import { LocalizedLink as Link } from "./LocalizedLink";
import type { CSSProperties } from "react";
import { dexes, dexSections, type DexId } from "@/lib/dex";
import { useLanguage } from "./Language";

export function DexHeader({ id, section = "" }: { id: DexId; section?: string }) {
  const { pick } = useLanguage();
  const dex = dexes.find(item => item.id === id)!;
  const current = dexSections(id).find(tab => tab.slug === section);
  return <div className="dex-header" style={{ "--dex-accent": dex.color } as CSSProperties}>
    <div className="dex-breadcrumb"><Link href="/">{pick("协议总览", "Protocol overview")}</Link><span>/</span><span>{dex.name}</span></div>
    <div className="dex-title"><span className="dex-avatar">{dex.mark}</span><div><h1>{dex.name}<small>{section && current ? pick(current.zh, current.en) : dex.symbol}</small></h1><p>{pick(dex.scopeZh, dex.scopeEn)}</p></div></div>
    <nav className="dex-tabs" aria-label={pick(`${dex.name} 板块`, `${dex.name} sections`)}>{dexSections(id).map(tab => <Link key={tab.slug} href={`/dex/${id}${tab.slug ? `/${tab.slug}` : ""}`} aria-current={section === tab.slug ? "page" : undefined}>{pick(tab.zh, tab.en)}</Link>)}</nav>
  </div>;
}
