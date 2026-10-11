export const dexes = [
  { id: "hyperliquid", name: "Hyperliquid", navZh: "Hyperliquid", navEn: "Hyperliquid", symbol: "HYPE", mark: "H", color: "#16836b", zh: "回购支出与逐笔成交证据", en: "Buyback spending & execution evidence", scopeZh: "按 Assistance Fund 实际成交核算回购；页面展示 90 日滚动窗口。", scopeEn: "Buybacks are measured from Assistance Fund executions in a rolling 90-day window." },
  { id: "variational", name: "Variational", navZh: "Variational（深度数据）", navEn: "Variational (Deep Data)", symbol: "VAR", mark: "V", color: "#456bcc", zh: "市场结构与实验性价值参考", en: "Market structure & experimental value reference", scopeZh: "Variational 已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR；本站将协议金库每日正向 USDC 余额增量作为实验参考，但不把余额变化描述为已确认收入或真实回购。", scopeEn: "Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn after TGE. perpdex.io uses positive daily treasury USDC balance changes as an experimental reference, without treating balance changes as confirmed revenue or executed buybacks." },
  { id: "aster", name: "Aster", navZh: "Aster", navEn: "Aster", symbol: "ASTER", mark: "A", color: "#95692d", zh: "每日回购与历史记录", en: "Daily buybacks & historical records", scopeZh: "依据官方 99% 日费用回购机制，以公开买回钱包成交聚合支出。", scopeEn: "Spending is aggregated from the public buyback wallet under Aster's official 99%-of-daily-fees mechanism." },
  { id: "lighter", name: "Lighter", navZh: "Lighter", navEn: "Lighter", symbol: "LIT", mark: "L", color: "#525a67", zh: "成交规模与实际回购金额", en: "Trading scale & actual buyback value", scopeZh: "LIT 回购金额采用 DefiLlama Holders Revenue（Treasury 市场买回）日度汇总；该口径不等于 LIT 销毁数量。", scopeEn: "LIT buyback value uses DefiLlama Holders Revenue daily aggregates for treasury market purchases; this is not a measure of LIT burned." },
] as const;
export type DexId = typeof dexes[number]["id"];
export type CapturePoint = { day: string; capture: string | null; balance: string | null; volume: string | null; per_billion: string | null; coverage: string; volume_coverage: string; run_id: string | null; captured_at: string | null; volume_captured_at: string | null; reason: string | null; estimated: boolean };
export type CapturePlatform = { id: string; token: string; unit: string; kind: string; source: string; series: CapturePoint[]; available_days: number; volume_available_days: number; cumulative_buyback: string | null; cumulative_verified_days: number; cumulative_since: string | null; cumulative_basis: string; buyback_24h?: string | null; buyback_7d?: string | null; buyback_30d?: string | null; source_updated_at?: string | null; source_latest_day?: string | null; source_name?: string | null; burn_status?: string | null; annualized_reference_7d: string | null; annualized_reference_30d: string | null; annualized_reference_unit: string | null; data_status: string };
export type VariationalBusinessPoint = {
  day: string;
  perp_volume: string | null;
  swap_volume: string | null;
  reference_buyback: string | null;
  treasury_income: string | null;
  income_per_billion: string | null;
  treasury_change: string | null;
  daily_treasury_increase: string | null;
  coverage: string;
  volume_coverage?: string;
  treasury_coverage?: string;
  volume_source?: string | null;
  volume_observed_at?: string | null;
  volume_snapshot_delay_seconds?: number | null;
  volume_market_count?: number | null;
  missing_fields?: string[];
  reason: string;
};
export type VariationalBusinessData = { reference_rate: string; reference_basis: string; reference_note: string; business_value_basis: string; series: VariationalBusinessPoint[] };
export function dexSections(id: DexId) {
  if (id === "variational") return [
    { slug: "", zh: "平台总览", en: "Overview" }, { slug: "treasury", zh: "协议金库", en: "Treasury" },
    { slug: "markets", zh: "市场", en: "Markets" },
    { slug: "swap-costs", zh: "模拟执行成本（Swap）", en: "Estimated Execution Cost (Swap)" },
    { slug: "listings", zh: "上市追踪", en: "Listings" },
    { slug: "settlements", zh: "结算账本", en: "Settlement Ledger" },
    { slug: "onchain", zh: "链上核验数据", en: "On-chain Verification" },
    { slug: "data-health", zh: "数据与健康", en: "Data Health" },
  ];
  return [{ slug: "", zh: "回购总览", en: "Buybacks" },
    ...(id === "hyperliquid" ? [{ slug: "executions", zh: "逐笔成交", en: "Executions" }] : [])];
}
