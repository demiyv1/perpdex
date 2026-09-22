"use client";
import Link from "next/link";
import type { CSSProperties } from "react";
import { dexes, dexSections, type DexId } from "@/lib/dex";
import { useLanguage } from "./Language";

export function DexHeader({ id, section = "" }: { id: DexId; section?: string }) {
  const { pick } = useLanguage();
  const dex = dexes.find(item => item.id === id)!;
  return <div className="dex-header" style={{ "--dex-accent": dex.color } as CSSProperties}>
    <div className="dex-breadcrumb"><Link href="/">{pick("DEX 总览", "DEX overview")}</Link><span>/</span><span>{dex.name}</span></div>
    <div className="dex-title"><span className="dex-avatar">{dex.mark}</span><div><h1>{dex.name}<small>{dex.symbol}</small></h1><p>{pick(dex.scopeZh, dex.scopeEn)}</p></div><span className="dex-window">30D<span>{pick("每日快照", "Daily snapshots")}</span></span></div>
    <nav className="dex-tabs" aria-label={pick(`${dex.name} 板块`, `${dex.name} sections`)}>{dexSections(id).map(tab => <Link key={tab.slug} href={`/dex/${id}${tab.slug ? `/${tab.slug}` : ""}`} aria-current={section === tab.slug ? "page" : undefined}>{pick(tab.zh, tab.en)}</Link>)}</nav>
  </div>;
}
