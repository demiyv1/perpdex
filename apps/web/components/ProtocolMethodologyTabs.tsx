"use client";

import { useState } from "react";
import { useLanguage } from "./Language";
import { Panel, StatusBadge } from "./UI";

type Source = { label: string; href: string };
type Method = { title: string; body: string; formula?: string; tags?: string[]; sources?: Source[] };
type ProtocolId = "variational" | "hyperliquid" | "aster" | "lighter";
type LocalMethod = { zh: string; en: string; bodyZh: string; bodyEn: string; formula?: string; tags: string[]; sources?: Source[] };

const protocolMethods: Record<Exclude<ProtocolId, "variational">, LocalMethod[]> = {
  hyperliquid: [
    { zh:"官方数据与采集频率", en:"Official sources and cadence", bodyZh:"成交额来自官方 info endpoint 的 perp 与 spot asset contexts，在每日 00:10 UTC 保存前一日边界的 trailing 24H 值。Assistance Fund 回购成交同样每日采集一次；网页和 API 只读 PostgreSQL，不在访问时请求上游。", bodyEn:"Volume comes from the official info endpoint's perp and spot asset contexts, sampled once daily at 00:10 UTC as a trailing-24h value. Assistance Fund executions are also captured daily; public pages and APIs read PostgreSQL only.", tags:["OFFICIAL API","DAILY 00:10 UTC","NO REQUEST-TIME FETCH"], sources:[{label:"Hyperliquid · Info endpoint",href:"https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint"}] },
    { zh:"回购口径", en:"Buyback basis", bodyZh:"官方说明 Assistance Fund 会把交易费自动转换为 HYPE，并从流通量和总供应量中销毁。本站只汇总官方账户 HYPE/USDC 的已执行买入，支付额为成交价格 × 数量；部分覆盖日不会伪装成完整日。", bodyEn:"Hyperliquid states that the Assistance Fund automatically converts trading fees into HYPE and burns the HYPE. perpdex.io aggregates only executed HYPE/USDC purchases by the official account; spend equals execution price × quantity and partial days remain partial.", formula:"buyback_spend = Σ(execution_price × execution_quantity)", tags:["EXECUTED FILLS","HYPE / USDC","PARTIAL STAYS PARTIAL"], sources:[{label:"Hyperliquid · Fees",href:"https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees"}] },
    { zh:"留存与限制", en:"Retention and limits", bodyZh:"页面显示最近 90 个完整 UTC 日。PostgreSQL 仅保留 92 日循环窗口，用两日缓冲支持补采和日界计算；原始响应保留 90 日，不做异地归档。该累计值不是协议成立以来的终身回购。", bodyEn:"The UI shows the latest 90 complete UTC days. PostgreSQL keeps a rolling 92-day window to support retries and boundary calculations; raw payloads remain for 90 days with no offsite archive. The total is not protocol-lifetime buybacks.", tags:["90D DISPLAY","92D DATABASE","90D RAW"] },
  ],
  aster: [
    { zh:"官方数据与采集频率", en:"Official sources and cadence", bodyZh:"Perp 与 Spot 成交额来自 Aster 官方 24H ticker，在每日 00:10 UTC 保存一次。回购买回钱包成交通过官方公开 RPC 按闭合 UTC 日读取；网页不直接调用 Aster。", bodyEn:"Perp and spot volume comes from Aster's official 24h tickers and is sampled once daily at 00:10 UTC. Buyback-wallet fills are read from the official public RPC for a closed UTC day; the browser never calls Aster directly.", tags:["OFFICIAL API","DAILY 00:10 UTC","SERVER SIDE"] },
    { zh:"99% 日费用回购口径", en:"99% daily-fee buyback basis", bodyZh:"Aster 官方当前说明 99% 的每日平台费用用于自动买回 ASTER，并通过公开买回钱包执行。本站使用该钱包中 ASTER/USDT 的实际买入成交计算支出，不用公告金额替代成交。", bodyEn:"Aster currently states that 99% of daily platform fees automatically buy back ASTER through the public buyback wallet. perpdex.io measures actual ASTER/USDT purchases by that wallet and does not substitute announced amounts for executions.", formula:"buyback_spend_usdt = Σ(price × quantity)", tags:["99% DAILY FEES","EXECUTED FILLS","USDT"], sources:[{label:"Aster · Tokenomics",href:"https://docs.asterdex.com/usdaster-token/tokenomics"}] },
    { zh:"留存与限制", en:"Retention and limits", bodyZh:"页面显示 90 日，数据库保留 92 日循环窗口，原始成交响应保留 90 日。官方 RPC 没有稳定逐笔交易哈希，因此保存窗口哈希和完整性状态，不伪造链上哈希。", bodyEn:"The UI shows 90 days, PostgreSQL retains a rolling 92-day window and raw fill responses remain for 90 days. The official RPC does not expose stable per-fill transaction hashes, so perpdex.io stores window hashes and completeness instead of inventing chain hashes.", tags:["90D DISPLAY","92D DATABASE","NO FABRICATED HASH"] },
  ],
  lighter: [
    { zh:"官方成交额", en:"Official volume", bodyZh:"24H 成交额来自 Lighter 官方 exchangeStats，在每日 UTC 日界后保存一次。该数值是采集时的 trailing 24H，不是逐笔重建的自然日成交额。", bodyEn:"24h volume comes from Lighter's official exchangeStats endpoint and is sampled once after each UTC boundary. It is the provider's trailing-24h value at capture time, not a trade-by-trade calendar-day reconstruction.", tags:["OFFICIAL API","DAILY 00:10 UTC","TRAILING 24H"] },
    { zh:"L2 回购成交口径", en:"L2 buyback execution basis", bodyZh:"Lighter 官方说明交易费收入用于每日 24 小时 TWAP 回购。本站从官方 systemConfig 动态读取 fee collector 系统账户，并只汇总该账户在 LIT/USDC 现货市场作为买方的公开 L2 已执行成交；支付额为价格 × 数量。Ethereum 只锚定批次，L2 交易哈希不冒充 Ethereum 交易哈希。", bodyEn:"Lighter documents a daily 24-hour TWAP funded by trading-fee revenue. perpdex.io resolves the fee-collector system account from official systemConfig and aggregates only public executed L2 LIT/USDC trades where that account is the bidder; spend equals price × size. Ethereum only anchors batches, so L2 transaction hashes are not presented as Ethereum transaction hashes.", formula:"buyback_spend_usdc = Σ(price × size) where bid_account_id = fee_collector_account_index", tags:["PUBLIC L2 LEDGER","SYSTEM ACCOUNT BID","NO L1 MISLABEL"], sources:[{label:"Lighter · LIT Utility",href:"https://docs.lighter.xyz/about-lighter/lit-utility"},{label:"Lighter · API",href:"https://docs.lighter.xyz/trading/api"}] },
    { zh:"覆盖与最小留存", en:"Coverage and minimal retention", bodyZh:"公开 recentTrades 只有最近 100 笔且无历史游标，因此服务器用单个常驻进程每 30 秒连续采样，并通过上一笔 trade_id 是否仍在窗口内判断是否漏数。数据库只保留命中的协议买入成交、一个当前游标和每天一条覆盖状态；不保存其余 LIT/USDC 市场成交。页面显示 90 日，数据库保留 92 日循环窗口；链路中断的日期只显示部分小计，不伪装成完整日。", bodyEn:"The public recentTrades endpoint exposes only the latest 100 trades with no historical cursor, so one resident process samples every 30 seconds and detects gaps by checking whether the prior trade_id remains in the next window. PostgreSQL stores only matched protocol buys, one current cursor and one coverage row per day; unrelated LIT/USDC trades are discarded. The UI shows 90 days and the database retains 92 rolling days; discontinuous days remain observed subtotals rather than complete-day values.", tags:["30S SAMPLE","MATCHED FILLS ONLY","92D DATABASE","GAP DETECTION"] },
  ],
};

export function ProtocolMethodologyTabs({ variationalZh, variationalEn }: { variationalZh: Method[]; variationalEn: Method[] }) {
  const { locale, pick } = useLanguage();
  const [active, setActive] = useState<ProtocolId>("variational");
  const protocols: Array<{ id: ProtocolId; label: string }> = [
    { id:"variational", label:"Variational" }, { id:"hyperliquid", label:"Hyperliquid" },
    { id:"aster", label:"Aster" }, { id:"lighter", label:"Lighter" },
  ];
  const methods: LocalMethod[] = active === "variational"
    ? variationalZh.map((item, index) => ({ zh:item.title, en:variationalEn[index]?.title ?? item.title, bodyZh:item.body, bodyEn:variationalEn[index]?.body ?? item.body, formula:item.formula, tags:item.tags ?? [], sources:item.sources }))
    : protocolMethods[active];
  return <>
    <div className="method-platform-tabs" role="tablist" aria-label={pick("按协议切换指标与方法", "Methodology by protocol")}>
      {protocols.map(protocol => <button key={protocol.id} type="button" role="tab" aria-selected={active === protocol.id} aria-controls={`methodology-${protocol.id}`} onClick={() => setActive(protocol.id)}>{protocol.label}</button>)}
    </div>
    <section id={`methodology-${active}`} role="tabpanel" aria-label={protocols.find(item => item.id === active)?.label}>
      <div className="method-layout">
        <aside className="method-nav">{methods.map((item,index) => <a key={item.zh} href={`#method-${active}-${index}`}>{String(index + 1).padStart(2,"0")} · {pick(item.zh,item.en)}</a>)}</aside>
        <div className="method-content">{methods.map((item,index) => <Panel key={item.zh} title={pick(item.zh,item.en)} sub={`${protocols.find(protocol => protocol.id === active)?.label.toUpperCase()} · METHOD ${String(index + 1).padStart(2,"0")}`}><div id={`method-${active}-${index}`} className="method-copy"><p>{pick(item.bodyZh,item.bodyEn)}</p>{item.formula && <code className="method-formula">{item.formula}</code>}{item.sources && <div className="method-sources">{item.sources.map(source => {
          const href = locale === "en" && source.href.startsWith("/") ? `/en${source.href}` : source.href;
          const external = !source.href.startsWith("/");
          return <a key={source.href} href={href} target={external ? "_blank" : undefined} rel={external ? "noreferrer" : undefined}>{source.label} ↗</a>;
        })}</div>}</div>{item.tags.length > 0 && <div className="schema-row">{item.tags.map(tag => <StatusBadge key={tag}>{tag}</StatusBadge>)}</div>}</Panel>)}</div>
      </div>
    </section>
  </>;
}
