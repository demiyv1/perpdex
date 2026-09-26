export const dexes = [
  { id: "hyperliquid", name: "Hyperliquid", symbol: "HYPE", mark: "H", color: "#16836b", zh: "回购支出与逐笔成交证据", en: "Buyback spending & execution evidence", scopeZh: "按成交核算实际回购，保留逐笔记录与每日覆盖。", scopeEn: "Executed buybacks with trade-level records and daily coverage." },
  { id: "variational", name: "Variational", symbol: "VAR", mark: "V", color: "#456bcc", zh: "市场结构与实验性价值参考", en: "Market structure & experimental value reference", scopeZh: "Variational 已宣布 TGE 后拟将进入协议金库的收入 100% 用于回购并销毁 VAR；CarryScope 以协议金库每日正向 USDC 余额增量的 100% 作为实验参考，但不把余额变化描述为已确认收入或真实回购。", scopeEn: "Variational intends to use 100% of treasury-directed revenue for VAR buy-and-burn after TGE. CarryScope uses 100% of positive daily treasury USDC balance changes as an experimental reference, without treating balance changes as confirmed revenue or executed buybacks." },
  { id: "aster", name: "Aster", symbol: "ASTER", mark: "A", color: "#95692d", zh: "每日回购与历史记录", en: "Daily buybacks & historical records", scopeZh: "以实际成交聚合回购支出，按 UTC 日期保留来源证据。", scopeEn: "Buyback spending aggregated from executions, with evidence by UTC date." },
  { id: "lighter", name: "Lighter", symbol: "LIT", mark: "L", color: "#525a67", zh: "回购观测与覆盖状态", en: "Buyback tracking & coverage", scopeZh: "仅展示可核验成交；授权缺失期间金额留空。", scopeEn: "Verifiable executions only. Amounts remain empty while access is unavailable." },
] as const;
export type DexId = typeof dexes[number]["id"];
export type CapturePoint = { day: string; capture: string | null; balance: string | null; volume: string | null; per_billion: string | null; coverage: string; volume_coverage: string; run_id: string | null; captured_at: string | null; volume_captured_at: string | null; reason: string | null; estimated: boolean };
export type CapturePlatform = { id: string; token: string; unit: string; kind: string; source: string; series: CapturePoint[]; available_days: number; volume_available_days: number; cumulative_buyback: string | null; cumulative_verified_days: number; cumulative_since: string | null; cumulative_basis: string; annualized_reference_7d: string | null; annualized_reference_30d: string | null; annualized_reference_unit: string | null };
export type VariationalBusinessPoint = { day: string; perp_volume: string | null; swap_volume: string | null; reference_buyback: string | null; treasury_income: string | null; income_per_billion: string | null; treasury_change: string | null; daily_treasury_increase: string | null; coverage: string; reason: string };
export type VariationalBusinessData = { reference_rate: string; reference_basis: string; reference_note: string; business_value_basis: string; series: VariationalBusinessPoint[] };
export function dexSections(id: DexId) {
  if (id === "variational") return [
    { slug: "", zh: "平台总览", en: "Overview" }, { slug: "treasury", zh: "协议金库", en: "Treasury" },
    { slug: "markets", zh: "市场", en: "Markets" }, { slug: "listings", zh: "上市追踪", en: "Listings" },
    { slug: "olp", zh: "链上核验数据", en: "On-chain Verification Data" }, { slug: "data-health", zh: "数据与健康", en: "Data Health" },
  ];
  return [{ slug: "", zh: "回购总览", en: "Buybacks" },
    ...(id === "hyperliquid" ? [{ slug: "executions", zh: "逐笔成交", en: "Executions" }] : [])];
}
