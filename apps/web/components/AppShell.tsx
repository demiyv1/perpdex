"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { LanguageToggle, useLanguage } from "./Language";

import { dexes } from "@/lib/dex";
import { hasActivePartnerLinks } from "@/lib/partner-links";
import { NavIcon } from "./NavIcon";
import { LocalizedLink as Link } from "./LocalizedLink";

const nav = [
  { href: "/buybacks", zh: "价值捕获", en: "Value Capture", mark: "购", disabled: false },
  { href: "/experiments/long-hold", zh: "长期成本对照", en: "Long-Hold Study", mark: "验", disabled: false },
  { href: "/research", zh: "独立研究", en: "Research", mark: "研", disabled: false },
  { href: "/methodology", zh: "指标与方法", en: "Methodology", mark: "法", disabled: false },
];

export function AppShell({ children }: { children: ReactNode }) {
  const { pick } = useLanguage();
  const pathname = usePathname();
  const logicalPath = pathname.replace(/^\/en(?=\/|$)/, "") || "/";
  const legalRoutes = ["/about", "/disclaimer", "/privacy", "/terms", "/data-corrections", "/partners"];
  const legalPage = legalRoutes.includes(logicalPath);
  const researchPage = logicalPath === "/research" || logicalPath.startsWith("/research/") || logicalPath.startsWith("/author/");
  const monthlyReportPage = logicalPath.startsWith("/research/monthly/");
  const editorialPage = legalPage || researchPage;
  const dexPage = logicalPath.startsWith("/dex/");
  const dex = dexes.find(item => logicalPath.startsWith(`/dex/${item.id}`));
  const buybacksIsCurrent = logicalPath === "/buybacks";
  const marketsIsLive = logicalPath === "/markets";
  const overviewIsLive = logicalPath === "/";
  const listingsIsLive = logicalPath === "/listings";
  const experimentIsLive = logicalPath.startsWith("/experiments/long-hold");
  const olpIsCurrent = logicalPath.startsWith("/olp");
  const healthIsLive = logicalPath === "/data-health";
  const methodologyIsCurrent = logicalPath === "/methodology";
  const livePage = dexPage || buybacksIsCurrent || overviewIsLive || marketsIsLive || listingsIsLive || experimentIsLive || olpIsCurrent || healthIsLive || methodologyIsCurrent;
  const pageMode = researchPage ? pick("独立研究", "Independent research") : legalPage ? pick("法律与数据治理", "Legal & data governance") : dexPage ? pick("DEX 独立板块", "DEX workspace") : buybacksIsCurrent ? pick("每日价值捕获", "Daily value capture") : overviewIsLive ? pick("每日总览", "Daily overview") : marketsIsLive ? pick("实时市场", "Live markets") : listingsIsLive ? pick("实时上市追踪", "Live listings") : experimentIsLive ? pick("实时实验", "Live study") : olpIsCurrent ? pick("链上核验", "On-chain verification") : healthIsLive ? pick("实时健康", "Live health") : methodologyIsCurrent ? pick("版本化方法", "Versioned method") : pick("冻结样本", "Frozen fixture");
  const pageStamp = monthlyReportPage ? "RESEARCH · MONTHLY · VARIATIONAL" : researchPage ? "RESEARCH · INDEX" : legalPage ? "LEGAL v1.0" : overviewIsLive ? pick("滚动 90 天", "Rolling 90 days") : dexPage ? pick("UTC · 按指标更新", "UTC · per-metric cadence") : buybacksIsCurrent ? "00:10 UTC" : methodologyIsCurrent ? "METHOD v2026-09-27" : livePage ? pick("刷新 ≤ 60 秒", "Refresh ≤ 60s") : "2026-09-12 00:15";
  const bannerTitle = dexPage ? `${dex?.name ?? "DEX"} · ${pick("独立数据工作区", "data workspace")}` : buybacksIsCurrent ? pick("回购与协议金库", "Buybacks & protocol treasury") : overviewIsLive
    ? pick("研究总览已接入", "Research overview connected")
    : marketsIsLive
    ? pick("市场数据接入", "Market data connected")
    : listingsIsLive
      ? pick("上市发现事件已接入", "Listing discovery connected")
    : experimentIsLive
      ? pick("长期对照链路已接入", "Long-hold study connected")
      : olpIsCurrent
        ? pick("OLP 独立核验建设中", "Independent OLP verification in progress")
      : healthIsLive
        ? pick("生产健康数据已接入", "Production health connected")
        : methodologyIsCurrent
          ? pick("研究方法已同步", "Methodology synchronized")
      : pick("演示数据", "Demo data");
  const bannerText = dexPage ? dex?.id === "variational"
    ? pick("快照按 UTC 日记录，市场数据按页面时间更新。VAR 金库余额不计作实际回购；缺失数据保持空值。", "Snapshots use UTC dates; market timestamps are shown per view. VAR treasury balances are not executed buybacks; missing data stays empty.")
    : dex?.id === "lighter"
      ? pick("成交额按 UTC 日界记录；LIT 回购金额来自 DefiLlama Holders Revenue，表示 Treasury 在市场买回 LIT 的美元金额，不代表 LIT 已销毁。采集失败时保留上次有效值。", "Volume is recorded at the UTC boundary. LIT buyback value comes from DefiLlama Holders Revenue and represents USD spent by the treasury buying LIT in the market; it does not measure LIT burned. The last valid value is retained after collection failures.")
      : pick("官方成交额与可核验回购按 UTC 日界记录；页面展示 90 日，数据库采用 92 日循环留存。", "Official volume and verifiable buybacks are recorded at the UTC boundary; the UI shows 90 days and PostgreSQL retains a rolling 92-day window.")
    : buybacksIsCurrent ? pick("逐日保存成交与原始证据 · 覆盖状态以各日期为准 · 不将余额或公告计入回购", "Daily executions and source evidence · check coverage for each date · balances and announcements are not purchases") : overviewIsLive
    ? pick("正在汇总 Swap 市场、长期对照实验与上市事件的生产只读数据 · 样本门槛未满足前不生成平台排名", "Aggregating production read-only Swap market, long-hold study and listing-event data · no venue ranking is produced before sample gates pass")
    : marketsIsLive
    ? pick("Markets 已接入 Variational 官方公开接口 · 实际模式以页面 DATA MODE 为准 · 跨平台研究结论仍受门禁约束", "Markets uses Variational's official public endpoint · DATA MODE identifies the active source · cross-venue conclusions remain gated")
    : listingsIsLive
      ? pick("正在读取生产事件账本 · 覆盖自本站监测起点开始 · 首次发现不等于官方上市时间", "Reading the production event ledger · coverage begins at the perpdex.io monitoring baseline · first seen is not an official listing timestamp")
    : experimentIsLive
      ? pick("正在使用服务器实时采集与持久化证据 · 已满足全部闸门的标的进入 VALIDATED_EXPERIMENT / ACTIVE · 新标的在未满足闸门时保持 PRESTART_CAPTURE", "Using live server collection and persisted evidence · fully gated assets enter VALIDATED_EXPERIMENT / ACTIVE · new assets remain PRESTART_CAPTURE until ready")
      : olpIsCurrent
        ? pick("Factory 历史回填、完整 Multicall 与链上 Transfer 对账通过前保持 BACKFILLING，不发布验证结论", "Remains BACKFILLING until Factory history, complete Multicall and on-chain transfer reconciliation pass")
      : healthIsLive
        ? pick("展示采集、时段核验与长期成本对照的实时运行状态 · 失败和陈旧数据会明确告警", "Live status for collection, schedule verification and the long-hold cost study · failures and stale data are surfaced explicitly")
        : methodologyIsCurrent
          ? pick("当前公开方法版本已包含 Swap rates / points 结算、正负现金流、不可变修正血缘、融资曲线与 CSV 审计口径", "The current public method covers Swap rates / points settlement, cashflow signs, immutable correction lineage, funding curves and CSV audit semantics")
      : pick("冻结匿名 fixture · 非真实市场状态或研究结论 · 生产发布保持阻断", "Frozen anonymized fixture · not live market status or research conclusions · production publication remains blocked");
  const bannerStatus = dexPage ? (dex?.id === "variational" ? "LIVE / MIXED CADENCE" : "LIVE / DAILY MINIMAL") : buybacksIsCurrent ? "DAILY / EVIDENCE" : overviewIsLive ? "LIVE OVERVIEW" : marketsIsLive ? "LIVE DATA" : listingsIsLive ? "LIVE EVENTS" : experimentIsLive ? "LIVE EXPERIMENT" : olpIsCurrent ? "BACKFILLING / GATED" : healthIsLive ? "LIVE HEALTH" : methodologyIsCurrent ? "CURRENT" : "NOT_TESTED";
  const statusDisclosure = <details data-nosnippet="" className={`demo-banner ${livePage ? "live-banner" : ""}`}><summary><span className="source-dot" />{pick("数据状态与口径", "Data status & scope")}<strong>{bannerTitle}</strong><span className={`status-pill ${livePage ? "info" : "warning"}`}>{bannerStatus}</span></summary><div className="source-details" role="status">
          <strong>{bannerTitle}</strong>
          <span>{bannerText}</span>
          </div></details>;
  return (
    <div className="app-frame product-shell">
      <aside className="product-sidebar" data-nosnippet="">
        <Link className="product-brand" href="/" aria-label="perpdex.io · Perpetual DEX Data & Research"><span>perpdex.io<small>PERPETUAL DEX DATA &amp; RESEARCH</small></span></Link>
        <nav className="product-nav" aria-label={pick("主要导航", "Primary navigation")}>
          <Link href="/" aria-current={overviewIsLive ? "page" : undefined}><NavIcon mark="总" /><span>{pick("协议总览", "Overview")}</span></Link>
          <span className="product-nav-label">{pick("协议平台", "PROTOCOLS")}</span>
          {dexes.map(dex => <Link key={dex.id} href={`/dex/${dex.id}`} aria-current={logicalPath.startsWith(`/dex/${dex.id}`) || (dex.id === "variational" && (marketsIsLive || listingsIsLive)) ? "page" : undefined}><span className={`protocol-glyph glyph-${dex.id}`} aria-hidden="true">{dex.mark}</span><span>{pick(dex.navZh, dex.navEn)}</span></Link>)}
          <span className="product-nav-label">{pick("研究与数据", "RESEARCH & DATA")}</span>
          {nav.map(({href,zh,en,mark,disabled}) => disabled
            ? <span key={href} className="product-nav-disabled" aria-disabled="true"><NavIcon mark={mark} /><span>{pick(zh,en)}</span><small>{pick("（待支持）", "(Pending)")}</small></span>
            : <Link key={href} href={href} aria-current={(href === "/research" ? researchPage : logicalPath.startsWith(href)) ? "page" : undefined}><NavIcon mark={mark} /><span>{pick(zh,en)}</span></Link>)}
          <a className="product-community-link" href="https://t.me/+Lx7UQM3AoRBkNjA1" target="_blank" rel="noopener noreferrer"><NavIcon mark="群" /><span>{pick("加入社区讨论", "Join Community")}</span><small>Telegram ↗</small></a>
        </nav>
        <div className="product-sidebar-foot"><span>UTC / DAILY SNAPSHOTS</span><p>{pick("独立数据研究", "Independent research")}</p></div>
      </aside>
      <main className="workspace">
        <header className="product-topbar" data-nosnippet=""><div><span>Workspace</span><span>/</span><strong>{dex?.name ?? pageMode}</strong></div><div><span className="topbar-cadence">{pageStamp}</span><LanguageToggle /></div></header>
        <div className="product-body">
        {!overviewIsLive && !dexPage && !editorialPage && statusDisclosure}
        <div className="page-content">{children}</div>
        {dexPage && statusDisclosure}
        <footer className="site-footer" data-nosnippet="">
          <p className="site-footer-disclaimer">{pick("本网站仅用于独立数据研究与信息展示，不构成投资、交易、法律、税务或会计建议，也不构成任何要约、招揽或推荐。数字资产及衍生品风险极高；数据可能延迟、缺失、修正或与来源方口径不同，请勿将本网站作为任何决策的唯一依据。", "For independent research and informational use only. Nothing on this site is investment, trading, legal, tax or accounting advice, or an offer, solicitation or recommendation. Digital assets and derivatives are high risk. Data may be delayed, incomplete, corrected or differ from source-provider definitions; do not rely on this site as the sole basis for any decision.")}</p>
          <nav aria-label={pick("法律与联系", "Legal and contact")}>
            <Link href="/about">{pick("关于本站", "About")}</Link>
            <Link href="/disclaimer">{pick("研究免责声明", "Research Disclaimer")}</Link>
            <Link href="/privacy">{pick("隐私政策", "Privacy")}</Link>
            <Link href="/terms">{pick("使用条款", "Terms")}</Link>
            <Link href="/data-corrections">{pick("数据纠错", "Data Corrections")}</Link>
            {hasActivePartnerLinks && <Link href="/partners">{pick("合作与佣金披露", "Partners & Commission Disclosure")}</Link>}
            <Link href="/methodology">{pick("研究方法", "Methodology")}</Link>
            <a href="https://t.me/+Lx7UQM3AoRBkNjA1" target="_blank" rel="noopener noreferrer">{pick("Telegram 社区讨论 ↗", "Telegram Community ↗")}</a>
            <a href="https://t.me/demiyv1" target="_blank" rel="noopener noreferrer">{pick("联系作者", "Contact")} · Telegram @demiyv1 ↗</a>
            <a href="https://x.com/0xkuncai" target="_blank" rel="noopener noreferrer">X · @0xkuncai ↗</a>
          </nav>
          <p className="site-footer-meta">{pick("perpdex.io 是独立研究网站，与页面所列协议均无隶属关系。除非另有标注，所有时间均为 UTC。第三方名称与商标归各自权利人所有。", "perpdex.io is an independent research website and is not affiliated with any protocol shown. Unless noted otherwise, all timestamps are UTC. Third-party names and marks belong to their respective owners.")}</p>
        </footer>
        </div>
      </main>
    </div>
  );
}
