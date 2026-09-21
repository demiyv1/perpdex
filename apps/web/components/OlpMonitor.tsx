"use client";

import Decimal from "decimal.js";
import * as echarts from "echarts";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLanguage } from "./Language";
import { EmptyState, MetricCard, Panel, StatusBadge } from "./UI";
import { cachedApiFetch } from "@/lib/api-cache";

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

type Envelope<T> = { data: T; meta: Record<string, unknown> };
type Overview = {
  timestamp: string | null;
  publication_status: string;
  data_scope?: string;
  onchain_verified_tvl?: string | null;
  official_tvl?: string | null;
  tvl_difference?: string | null;
  tvl_difference_pct?: string | null;
  verification_match?: string | null;
  settlement_pool_tvl?: string | null;
  core_olp_vault?: string | null;
  core_olp_injection_24h?: string | null;
  pool_to_core_olp_24h?: string | null;
  net_pool_deployment_24h?: string | null;
  counterparty_gross_deposit_24h?: string | null;
  loss_refund_verified?: string | null;
  loss_refund_official?: string | null;
  loss_refunded_24h?: string | null;
  total_oi?: string | null;
  gross_implied_olp_exposure?: string | null;
  total_pools?: number;
  active_pools_24h?: number;
  new_pools_24h?: number;
  atomic_settlements_24h?: number | null;
};
type MetricPoint = { timestamp: string; metric_key: string; value: string | null; source_classification: string; completeness: string };
type Pool = { pool_address: string; pool_uuid_string: string; created_at: string; creator_address: string; counterparties: string[]; current_usdc: string | null; inflow_24h: string; outflow_24h: string; net_flow_24h: string; atomic_settlements_24h: number | null; last_activity: string | null; active: boolean; creation_rfq_uuid_string: string | null; creation_parent_quote_uuid_string: string | null };
type Settlement = { timestamp: string; event_type: string; pool_address: string | null; tx_hash: string; party_one_amount: string | null; party_two_amount: string | null; reconciled: boolean | null };
type RiskMarket = { ticker: string; name: string; long_oi: string; short_oi: string; net_user_exposure: string; implied_olp_exposure: string; imbalance_ratio: string | null; funding_rate_raw: string | null; funding_interval_s: number | null; funding_rate_annualized: string | null; funding_annualized_label: string | null };
type Risk = { total_oi: string | null; gross_implied_olp_exposure: string | null; core_olp_vault: string | null; vault_to_gross_implied_exposure: string | null; largest_market_imbalance: RiskMarket | null };
type Anomaly = { timestamp: string; severity: string; type: string; entity: string; expected: string | null; actual: string | null; tx_hash: string | null; resolved: boolean };
type CursorPage<T> = { items: T[]; page: { limit: number; next_cursor: string | null; has_more: boolean } };

function decimal(value: string | null | undefined): Decimal | null {
  if (value === null || value === undefined || value === "") return null;
  try { return new Decimal(value); } catch { return null; }
}

function money(value: string | null | undefined): string {
  const parsed = decimal(value);
  if (!parsed) return "N/A";
  const abs = parsed.abs();
  const units: Array<[Decimal, string]> = [[new Decimal("1e9"), "B"], [new Decimal("1e6"), "M"], [new Decimal("1e3"), "K"]];
  for (const [unit, suffix] of units) if (abs.greaterThanOrEqualTo(unit)) return `${parsed.isNegative() ? "-" : ""}$${abs.div(unit).toDecimalPlaces(2).toFixed()}${suffix}`;
  return `${parsed.isNegative() ? "-" : ""}$${abs.toDecimalPlaces(2).toFixed()}`;
}

function signedMoney(value: string | null | undefined): string {
  const parsed = decimal(value);
  if (!parsed) return value === "0" ? "$0.00" : "N/A";
  return `${parsed.greaterThan(0) ? "+" : ""}${money(parsed.toFixed())}`;
}

function percent(value: string | null | undefined, alreadyPercent = false): string {
  const parsed = decimal(value);
  if (!parsed) return value === "0" ? "0.00%" : "N/A";
  return `${(alreadyPercent ? parsed : parsed.mul(100)).toDecimalPlaces(2).toFixed()}%`;
}

function chartNumber(value: string | null): number | null {
  const parsed = decimal(value);
  if (!parsed || !parsed.isFinite() || parsed.abs().greaterThan("1e18")) return null;
  return parsed.toNumber();
}

function SourceBadge({ children }: { children: string }) {
  const tone = children === "ONCHAIN_VERIFIED" ? "good" : children === "OFFICIAL_API" ? "info" : children === "DERIVED" ? "warning" : "muted";
  return <StatusBadge tone={tone}>{children}</StatusBadge>;
}

function OlpChart({ points, keys, labels }: { points: MetricPoint[]; keys: string[]; labels: Record<string, string> }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    const timestamps = Array.from(new Set(points.map((point) => point.timestamp))).sort();
    const lookup = new Map(points.map((point) => [`${point.timestamp}:${point.metric_key}`, point.value]));
    const palette = ["#34c4dd", "#b68cff", "#4fd0a0", "#e7ad4f"];
    chart.setOption({
      animationDuration: 350,
      backgroundColor: "transparent",
      grid: { left: 18, right: 20, top: 42, bottom: 30, containLabel: true },
      legend: { top: 8, textStyle: { color: "#89a0b3" } },
      tooltip: { trigger: "axis", backgroundColor: "#102437", borderColor: "#243b50", textStyle: { color: "#eff7fa" }, valueFormatter: (value: unknown) => money(String(value)) },
      xAxis: { type: "category", data: timestamps.map((value) => value.slice(5, 16).replace("T", " ")), axisLabel: { color: "#7890a2" }, axisLine: { lineStyle: { color: "#294158" } } },
      yAxis: { type: "value", scale: true, axisLabel: { color: "#7890a2", formatter: (value: number) => money(String(value)) }, splitLine: { lineStyle: { color: "#172b3d" } } },
      series: keys.map((key, index) => ({ name: labels[key] ?? key, type: "line", showSymbol: timestamps.length < 16, connectNulls: false, data: timestamps.map((timestamp) => chartNumber(lookup.get(`${timestamp}:${key}`) ?? null)), lineStyle: { width: 2, color: palette[index] }, itemStyle: { color: palette[index] } })),
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [keys, labels, points]);
  return <div className="olp-chart" ref={ref} />;
}

async function read<T>(path: string, preferCache: boolean): Promise<T> {
  const response = await cachedApiFetch(`${API_BASE}${path}`, {}, { preferCache });
  if (!response.ok) throw new Error(`${response.status}`);
  return (await response.json() as Envelope<T>).data;
}

export function OlpMonitor() {
  const { pick } = useLanguage();
  const [tab, setTab] = useState<"overview" | "settlement" | "risk" | "methodology">("overview");
  const [overview, setOverview] = useState<Overview | null>(null);
  const [tvl, setTvl] = useState<MetricPoint[]>([]);
  const [vault, setVault] = useState<MetricPoint[]>([]);
  const [flows, setFlows] = useState<MetricPoint[]>([]);
  const [riskHistory, setRiskHistory] = useState<MetricPoint[]>([]);
  const [pools, setPools] = useState<Pool[]>([]);
  const [poolSearch, setPoolSearch] = useState("");
  const [poolSort, setPoolSort] = useState<"balance" | "created">("balance");
  const [poolCursor, setPoolCursor] = useState<string | null>(null);
  const [poolCursorHistory, setPoolCursorHistory] = useState<Array<string | null>>([]);
  const [poolPage, setPoolPage] = useState<CursorPage<Pool>["page"] | null>(null);
  const [settlements, setSettlements] = useState<Settlement[]>([]);
  const [risk, setRisk] = useState<Risk | null>(null);
  const [markets, setMarkets] = useState<RiskMarket[]>([]);
  const [anomalies, setAnomalies] = useState<Anomaly[]>([]);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async (preferCache = true) => {
    try {
      const poolParams = new URLSearchParams({ limit: "50", sort: poolSort });
      if (poolSearch.trim()) poolParams.set("search", poolSearch.trim());
      if (poolCursor) poolParams.set("cursor", poolCursor);
      const [o, t, v, f, rh, p, s, r, m, a] = await Promise.all([
        read<Overview>("/api/v1/olp/overview", preferCache), read<MetricPoint[]>("/api/v1/olp/tvl/history?days=30", preferCache), read<MetricPoint[]>("/api/v1/olp/vault/history?days=30", preferCache), read<MetricPoint[]>("/api/v1/olp/flows?days=30", preferCache), read<MetricPoint[]>("/api/v1/olp/risk/history?days=30", preferCache), read<CursorPage<Pool>>(`/api/v1/olp/pools?${poolParams}`, preferCache), read<CursorPage<Settlement>>("/api/v1/olp/settlements?limit=50", preferCache), read<Risk>("/api/v1/olp/risk", preferCache), read<CursorPage<RiskMarket>>("/api/v1/olp/risk/markets?limit=50", preferCache), read<CursorPage<Anomaly>>("/api/v1/olp/anomalies?limit=50", preferCache),
      ]);
      setOverview(o); setTvl(t); setVault(v); setFlows(f); setRiskHistory(rh); setPools(p.items); setPoolPage(p.page); setSettlements(s.items); setRisk(r); setMarkets(m.items); setAnomalies(a.items); setError(null);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "UNKNOWN"); }
  }, [poolCursor, poolSearch, poolSort]);
  useEffect(() => {
    const initial = window.setTimeout(() => void refresh(true), 0);
    const timer = window.setInterval(() => void refresh(false), 60_000);
    return () => { window.clearTimeout(initial); window.clearInterval(timer); };
  }, [refresh]);

  const status = overview?.publication_status ?? "BACKFILLING";
  const labels = useMemo(() => ({ onchain_verified_tvl: pick("链上验证 TVL", "On-chain Verified TVL"), official_tvl: pick("官方 TVL", "Official TVL"), settlement_pool_tvl: pick("Settlement Pool TVL", "Settlement Pool TVL"), core_olp_vault: pick("Core OLP Vault", "Core OLP Vault"), loss_refund_verified: pick("Loss Refund", "Loss Refund"), core_olp_injection_24h: pick("Core 注入", "Core Injection"), pool_to_core_olp_24h: pick("Pool 回流", "Pool Return"), net_pool_deployment_24h: pick("净部署", "Net Deployment"), gross_implied_olp_exposure: "Gross Implied OLP Exposure", total_oi: pick("官方 Total OI", "Official Total OI") }), [pick]);

  return <>
    <div className="olp-status-strip"><SourceBadge>ONCHAIN_VERIFIED</SourceBadge><SourceBadge>OFFICIAL_API</SourceBadge><SourceBadge>DERIVED</SourceBadge><SourceBadge>EXPERIMENTAL</SourceBadge><StatusBadge tone="info">{overview?.data_scope ?? "OLP_CORE_LEDGER"}</StatusBadge><span>{pick("当前发布状态", "Publication state")}</span><StatusBadge tone={status === "READY_FOR_TEST_PUBLICATION" ? "good" : "warning"}>{status}</StatusBadge></div>
    {error && <div className="market-alert"><strong>REFRESH_FAILED</strong><span>{pick("保留最后成功数据；API 暂时不可用。", "Keeping the last successful view; API is temporarily unavailable.")} · {error}</span></div>}
    <div className="olp-tabs" role="tablist">
      {(["overview", "settlement", "risk", "methodology"] as const).map((value) => <button key={value} className={tab === value ? "active" : ""} onClick={() => setTab(value)}>{value === "overview" ? pick("总览", "Overview") : value === "settlement" ? "Settlement" : value === "risk" ? pick("风险敞口", "Risk") : pick("方法说明", "Methodology")}</button>)}
    </div>

    {tab === "overview" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid">
        <MetricCard label={{ zh: "链上验证 TVL", en: "Verified TVL" }} value={money(overview?.onchain_verified_tvl)} detail={{ zh: "Settlement Pools + Core OLP Vault", en: "Settlement Pools + Core OLP Vault" }} tone="good" validation={status} meta="ONCHAIN + DERIVED" />
        <MetricCard label={{ zh: "官方 TVL", en: "Official TVL" }} value={money(overview?.official_tvl)} detail={{ zh: "Variational /metadata/stats", en: "Variational /metadata/stats" }} tone="info" validation={status} meta="OFFICIAL API" />
        <MetricCard label={{ zh: "TVL 差值", en: "TVL Difference" }} value={signedMoney(overview?.tvl_difference)} detail={{ zh: `差异 ${percent(overview?.tvl_difference_pct, true)} · 非安全评分`, en: `${percent(overview?.tvl_difference_pct, true)} difference · not a safety score` }} tone="muted" validation={status} meta="DERIVED" />
        <MetricCard label={{ zh: "Core OLP Vault", en: "Core OLP Vault" }} value={money(overview?.core_olp_vault)} detail={{ zh: "Arbitrum 原生 USDC", en: "Arbitrum native USDC" }} tone="info" validation={status} meta="ONCHAIN VERIFIED" />
        <MetricCard label={{ zh: "24H 净资金部署", en: "24H Net Deployment" }} value={signedMoney(overview?.net_pool_deployment_24h)} detail={{ zh: "注入减回流，不等于盈亏", en: "Injection minus return; not PnL" }} tone="muted" validation={status} meta="DERIVED" />
        <MetricCard label={{ zh: "Gross Implied OLP Exposure", en: "Gross Implied OLP Exposure" }} value={money(overview?.gross_implied_olp_exposure)} detail={{ zh: "用户多空失衡绝对值之和", en: "Sum of absolute user OI imbalances" }} tone="warning" validation={status} meta="DERIVED" />
        <MetricCard label={{ zh: "Loss Refund Pool", en: "Loss Refund Pool" }} value={money(overview?.loss_refund_verified)} detail={{ zh: `官方 ${money(overview?.loss_refund_official)}`, en: `Official ${money(overview?.loss_refund_official)}` }} tone="info" validation={status} meta="ONCHAIN + OFFICIAL" />
      </div>
      {!overview?.onchain_verified_tvl && <EmptyState title={{ zh: "链上回填尚未完成", en: "Chain backfill is incomplete" }} reason={{ zh: "在 Factory Pool 数、完整 Multicall 和抽样对账通过前，不发布 Verified TVL。", en: "Verified TVL remains unpublished until Factory count, complete Multicall and sampled reconciliation pass." }} />}
      <div className="olp-chart-grid">
        <Panel title={{ zh: "链上验证 TVL 与官方 TVL", en: "Verified vs Official TVL" }} sub={{ zh: "同窗快照；时间差超过 120 秒不比较", en: "Time-aligned snapshots; no comparison beyond 120 seconds" }}><OlpChart points={tvl} keys={["onchain_verified_tvl", "official_tvl", "settlement_pool_tvl"]} labels={labels} /></Panel>
        <Panel title={{ zh: "Vault 与 Loss Refund", en: "Vault and Loss Refund" }} sub={{ zh: "可验证的 Arbitrum USDC 余额", en: "Verifiable Arbitrum USDC balances" }}><OlpChart points={vault} keys={["core_olp_vault", "loss_refund_verified"]} labels={labels} /></Panel>
        <Panel title={{ zh: "OLP 资本部署", en: "OLP Capital Deployment" }} sub={{ zh: "正值仅代表净投入，不等于亏损", en: "Positive means net deployment, not loss" }} className="span-2"><OlpChart points={flows} keys={["core_olp_injection_24h", "pool_to_core_olp_24h", "net_pool_deployment_24h"]} labels={labels} /></Panel>
        <Panel title={{ zh: "推定敞口与官方 OI", en: "Implied Exposure vs Official OI" }} sub={{ zh: "推定方向敞口不是已观测到的外部对冲仓位", en: "Implied directional exposure is not an observed external hedge position" }} className="span-2"><OlpChart points={riskHistory} keys={["gross_implied_olp_exposure", "total_oi"]} labels={labels} /></Panel>
      </div>
      <Panel title={{ zh: "研究异常", en: "Research Anomalies" }} sub={{ zh: "信息级差异不会自动解释为安全风险", en: "Informational differences are not automatically security risks" }}><div className="olp-anomaly-list">{anomalies.length ? anomalies.slice(0, 10).map((item) => <div key={`${item.type}:${item.entity}:${item.timestamp}`}><StatusBadge tone={item.resolved ? "muted" : item.severity === "ERROR" ? "critical" : "warning"}>{item.type}</StatusBadge><strong>{item.entity}</strong><span>{item.expected ?? "—"} → {item.actual ?? "—"}</span><small>{item.timestamp}</small></div>) : <span>{pick("暂无异常记录", "No anomaly records")}</span>}</div></Panel>
    </div>}

    {tab === "settlement" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid"><MetricCard label={{ zh: "Settlement Pools", en: "Settlement Pools" }} value={String(overview?.total_pools ?? 0)} detail={{ zh: "Factory 日志唯一 Pool", en: "Unique pools from Factory logs" }} meta="ONCHAIN VERIFIED" /><MetricCard label={{ zh: "24H 新增", en: "New Pools 24H" }} value={String(overview?.new_pools_24h ?? 0)} detail={{ zh: "PoolCreated", en: "PoolCreated" }} meta="ONCHAIN VERIFIED" /><MetricCard label={{ zh: "24H OLP 资金活跃", en: "OLP Capital Activity 24H" }} value={String(overview?.active_pools_24h ?? 0)} detail={{ zh: "仅统计 OLP 注入或回流", en: "OLP injections or returns only" }} meta="DERIVED" /><MetricCard label={{ zh: "用户清算事件", en: "User Settlement Events" }} value="N/A" detail={{ zh: "Core Ledger 模式不采集", en: "Not collected in Core Ledger mode" }} meta="NOT COLLECTED" /><MetricCard label={{ zh: "Settlement Pool TVL", en: "Settlement Pool TVL" }} value={money(overview?.settlement_pool_tvl)} detail={{ zh: "完整同区块 Multicall", en: "Complete same-block Multicall" }} meta="ONCHAIN VERIFIED" /><MetricCard label={{ zh: "Core 注入 24H", en: "Core Injection 24H" }} value={money(overview?.core_olp_injection_24h)} detail={{ zh: "仅 Core OLP → Pools", en: "Core OLP → Pools only" }} meta="ONCHAIN VERIFIED" /><MetricCard label={{ zh: "Counterparty Gross Deposit", en: "Counterparty Gross Deposit" }} value="N/A" detail={{ zh: "Core Ledger 模式不保留用户侧收据流", en: "Counterparty receipt flows are excluded" }} meta="NOT COLLECTED" /></div>
      <Panel title="Pool Explorer" sub={{ zh: "仅展示 Pool 注册、余额和 OLP 资金流；余额不等于 OLP 或用户权益", en: "Pool registry, balances and OLP flows only; balance is not OLP or user equity" }}><div className="filter-bar market-filter"><label className="search-field">{pick("搜索", "Search")}<input value={poolSearch} onChange={(event) => { setPoolSearch(event.target.value); setPoolCursor(null); setPoolCursorHistory([]); }} placeholder="Address / UUID" /></label><label>{pick("排序", "Sort")}<select value={poolSort} onChange={(event) => { setPoolSort(event.target.value as typeof poolSort); setPoolCursor(null); setPoolCursorHistory([]); }}><option value="balance">Balance</option><option value="created">Created</option></select></label></div><div className="table-scroll"><table><thead><tr><th>Pool</th><th>UUID</th><th>Current USDC</th><th>OLP Inflow 24H</th><th>Return to OLP 24H</th><th>OLP Net 24H</th><th>Last OLP Activity</th><th>{pick("创建时间", "Created")}</th><th>Creator</th><th>Counterparty</th><th>RFQ UUID</th></tr></thead><tbody>{pools.map((pool) => <tr key={pool.pool_address}><td><strong className="mono">{pool.pool_address.slice(0, 10)}…{pool.pool_address.slice(-6)}</strong><small>{pool.active ? "ACTIVE REGISTRY" : "INACTIVE"}</small></td><td className="mono">{pool.pool_uuid_string}</td><td>{money(pool.current_usdc)}</td><td>{money(pool.inflow_24h)}</td><td>{money(pool.outflow_24h)}</td><td>{signedMoney(pool.net_flow_24h)}</td><td>{pool.last_activity?.replace("T", " ").slice(0, 19) ?? "N/A"}</td><td>{pool.created_at?.replace("T", " ").slice(0, 19)} UTC</td><td className="mono">{pool.creator_address.slice(0, 10)}…</td><td className="mono">{pool.counterparties.length ? `${pool.counterparties[0].slice(0, 10)}…${pool.counterparties.length > 1 ? ` +${pool.counterparties.length - 1}` : ""}` : "N/A"}</td><td className="mono">{pool.creation_rfq_uuid_string ?? "N/A"}</td></tr>)}</tbody></table></div><div className="pagination-bar"><button disabled={poolCursorHistory.length === 0} onClick={() => { const history = [...poolCursorHistory]; const previous = history.pop() ?? null; setPoolCursorHistory(history); setPoolCursor(previous); }}>← {pick("上一页", "Previous")}</button><span>{pick("每页 50 条 · 游标分页", "50 per page · cursor pagination")}</span><button disabled={!poolPage?.has_more || !poolPage.next_cursor} onClick={() => { setPoolCursorHistory((history) => [...history, poolCursor]); setPoolCursor(poolPage?.next_cursor ?? null); }}>{pick("下一页", "Next")} →</button></div></Panel>
      <Panel title={{ zh: "近期 OLP 核心账本事件", en: "Recent OLP Core Ledger Events" }} sub={{ zh: "仅保留 PoolCreated 与 OLPToPoolTransfer", en: "PoolCreated and OLPToPoolTransfer only" }}><div className="table-scroll"><table><thead><tr><th>Time</th><th>Event</th><th>Pool</th><th>Amounts</th><th>Reconciliation</th><th>Tx</th></tr></thead><tbody>{settlements.map((event) => <tr key={`${event.tx_hash}:${event.event_type}`}><td>{event.timestamp.replace("T", " ").slice(0, 19)}</td><td><StatusBadge>{event.event_type}</StatusBadge></td><td className="mono">{event.pool_address ? `${event.pool_address.slice(0, 10)}…` : "N/A"}</td><td>{money(event.party_one_amount)} / {money(event.party_two_amount)}</td><td><StatusBadge tone={event.reconciled === true ? "good" : event.reconciled === false ? "critical" : "muted"}>{event.reconciled === null ? "NOT_APPLICABLE" : event.reconciled ? "PASS" : "FAIL"}</StatusBadge></td><td className="mono">{event.tx_hash.slice(0, 12)}…</td></tr>)}</tbody></table></div></Panel>
    </div>}

    {tab === "risk" && <div className="olp-tab-body">
      <div className="metric-grid olp-metric-grid"><MetricCard label={{ zh: "官方 Total OI", en: "Official Total OI" }} value={money(risk?.total_oi)} detail={{ zh: "Variational public stats", en: "Variational public stats" }} meta="OFFICIAL API" /><MetricCard label={{ zh: "Gross Implied OLP Exposure", en: "Gross Implied OLP Exposure" }} value={money(risk?.gross_implied_olp_exposure)} detail={{ zh: "不是实际外部对冲仓位", en: "Not an observed external hedge" }} meta="DERIVED" /><MetricCard label={{ zh: "Core OLP Vault", en: "Core OLP Vault" }} value={money(risk?.core_olp_vault)} detail={{ zh: "可验证 USDC", en: "Verifiable USDC" }} meta="ONCHAIN VERIFIED" /><MetricCard label={{ zh: "Vault / Gross Exposure", en: "Vault / Gross Exposure" }} value={percent(risk?.vault_to_gross_implied_exposure)} detail={{ zh: "仅供语境，不是偿付率", en: "Context only; not a solvency ratio" }} tone="muted" meta="EXPERIMENTAL CONTEXT" /><MetricCard label={{ zh: "最大市场失衡", en: "Largest Market Imbalance" }} value={risk?.largest_market_imbalance ? percent(risk.largest_market_imbalance.imbalance_ratio) : "N/A"} detail={{ zh: risk?.largest_market_imbalance?.ticker ?? "数据不足", en: risk?.largest_market_imbalance?.ticker ?? "Insufficient data" }} meta="DERIVED" /></div>
      <Panel title={{ zh: "Top Exposure Markets", en: "Top Exposure Markets" }} sub={{ zh: "按 abs(Long OI - Short OI) 排序", en: "Ranked by abs(Long OI - Short OI)" }}><div className="table-scroll"><table><thead><tr><th>Ticker</th><th>Long OI</th><th>Short OI</th><th>Net Users</th><th>Implied OLP</th><th>Imbalance</th><th>Funding p.a.</th></tr></thead><tbody>{markets.slice(0, 50).map((market) => <tr key={market.ticker}><td><strong>{market.ticker}</strong><small>{market.name}</small></td><td className="oi-long">{money(market.long_oi)}</td><td className="oi-short">{money(market.short_oi)}</td><td>{signedMoney(market.net_user_exposure)}</td><td>{signedMoney(market.implied_olp_exposure)}</td><td>{percent(market.imbalance_ratio)}</td><td>{market.funding_rate_annualized === null ? "N/A" : percent(market.funding_rate_annualized)} <small>{market.funding_annualized_label ?? ""}</small></td></tr>)}</tbody></table></div></Panel>
    </div>}

    {tab === "methodology" && <div className="olp-methodology"><article><SourceBadge>ONCHAIN_VERIFIED</SourceBadge><h2>{pick("链上独立验证", "Independent On-chain Verification")}</h2><p>{pick("直接读取 Arbitrum 合约、原生 USDC 余额、PoolCreated、OLPToPoolTransfer 与 Pool → Core OLP 回流。", "Direct Arbitrum contracts, native USDC balances, PoolCreated, OLPToPoolTransfer and Pool → Core OLP returns.")}</p></article><article><SourceBadge>OFFICIAL_API</SourceBadge><h2>{pick("官方公开数据", "Official Public Data")}</h2><p>Variational /metadata/stats · TVL · OI · 24H volume · Loss Refund.</p></article><article><SourceBadge>DERIVED</SourceBadge><h2>{pick("确定性计算", "Deterministic Derivation")}</h2><p>Net Exposure · Implied OLP Exposure · TVL Difference · Net Pool Deployment.</p></article><article><SourceBadge>EXPERIMENTAL</SourceBadge><h2>{pick("实验研究层", "Experimental Research")}</h2><p>{pick("不把推断描述成实际仓位、权益、偿付能力或对冲完成度。", "Inferences are never described as actual positions, equity, solvency or hedge completion.")}</p></article><div className="olp-method-warning"><strong>OLP_CORE_LEDGER</strong><p>{pick("为控制数据库、CPU 与 RPC 压力，本模式不采集 DepositedAtomic、BatchDepositedAtomic、普通 Deposit/Withdrawal、OtherPartyAdded 或用户侧收据流。相关指标明确显示 N/A，不显示为 0。", "To control database, CPU and RPC load, this mode excludes DepositedAtomic, BatchDepositedAtomic, ordinary Deposit/Withdrawal, OtherPartyAdded and counterparty receipt flows. Related metrics show N/A, never zero.")}</p></div><div className="olp-method-warning"><strong>{pick("禁止错误推断", "Prohibited inferences")}</strong><p>Pool balance ≠ OLP equity · Implied OLP Exposure ≠ actual external hedge · Hedging wallet cash ≠ hedge notional · Vault / exposure ≠ solvency ratio.</p></div></div>}
  </>;
}
