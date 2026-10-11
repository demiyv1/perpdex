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
    { zh:"LIT 实际回购金额口径", en:"Actual LIT buyback value basis", bodyZh:"本站读取 DefiLlama 的 dailyHoldersRevenue 汇总。DefiLlama 将该指标定义为 LIT Treasury 在市场买回 LIT 的美元金额，并在适配器中按 Treasury 的 LIT/USDC 买入计算。它不是总手续费、承诺回购额度或 LIT 销毁数量。", bodyEn:"perpdex.io reads DefiLlama's dailyHoldersRevenue aggregate. DefiLlama defines it as USD value spent by the LIT treasury buying LIT in the market and calculates treasury LIT/USDC purchases in its adapter. It is not total fees, pledged buyback capacity or LIT burned.", tags:["DEFILLAMA","HOLDERS REVENUE","BUYBACK ≠ BURN"], sources:[{label:"DefiLlama · Lighter Perps",href:"https://defillama.com/protocol/lighter-perps"},{label:"DefiLlama · Adapter source",href:"https://github.com/DefiLlama/dimension-adapters/blob/master/fees/lighterv2/index.ts"}] },
    { zh:"每日缓存与失败降级", en:"Daily cache and failure fallback", bodyZh:"现有服务端日任务每天只请求一次汇总接口，单次失败最多额外重试一次。校验成功后把累计统计与最近 180 个 UTC 日点写入现有 PostgreSQL 快照；网页只读取本站 API。上游失败时继续使用上次有效快照，超过 48 小时标记数据更新延迟，缺失值不按 0 处理。", bodyEn:"The existing server-side daily job requests the aggregate endpoint once per day, with at most one extra retry after failure. After validation it stores cumulative fields and the latest 180 UTC daily points in the existing PostgreSQL snapshot; the browser only reads the perpdex.io API. Upstream failure retains the last valid snapshot, marks delays beyond 48 hours and never converts missing values to zero.", tags:["DAILY FETCH","MAX 1 RETRY","180 UTC DAYS","LAST KNOWN GOOD"] },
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
