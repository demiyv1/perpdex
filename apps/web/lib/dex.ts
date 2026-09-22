export const dexes = [
  { id: "hyperliquid", name: "Hyperliquid", symbol: "HYPE", mark: "H", color: "#16836b", zh: "回购支出与逐笔成交证据", en: "Buyback spending & execution evidence", scopeZh: "按成交核算实际回购，保留逐笔记录与每日覆盖。", scopeEn: "Executed buybacks with trade-level records and daily coverage." },
  { id: "variational", name: "Variational", symbol: "VAR", mark: "V", color: "#456bcc", zh: "市场结构与参考价值捕获", en: "Market structure & reference capture", scopeZh: "Variational 未发币；以协议金库 USDC 的 30% 作为实验性参考口径，不代表真实回购成交。", scopeEn: "Variational is pre-TGE. 30% of protocol-treasury USDC is shown as an experimental reference, not executed buybacks." },
  { id: "aster", name: "Aster", symbol: "ASTER", mark: "A", color: "#95692d", zh: "每日回购与历史记录", en: "Daily buybacks & historical records", scopeZh: "以实际成交聚合回购支出，按 UTC 日期保留来源证据。", scopeEn: "Buyback spending aggregated from executions, with evidence by UTC date." },
  { id: "lighter", name: "Lighter", symbol: "LIT", mark: "L", color: "#525a67", zh: "回购观测与覆盖状态", en: "Buyback tracking & coverage", scopeZh: "仅展示可核验成交；授权缺失期间金额留空。", scopeEn: "Verifiable executions only. Amounts remain empty while access is unavailable." },
] as const;
export type DexId = typeof dexes[number]["id"];
export type CapturePoint = { day: string; capture: string | null; balance: string | null; volume: string | null; per_billion: string | null; coverage: string; volume_coverage: string; run_id: string | null; captured_at: string | null; volume_captured_at: string | null; reason: string | null; estimated: boolean };
export type CapturePlatform = { id: string; token: string; unit: string; kind: string; source: string; series: CapturePoint[]; available_days: number; volume_available_days: number; cumulative_buyback: string | null; cumulative_verified_days: number; cumulative_since: string | null; cumulative_basis: string };
export type VariationalBusinessPoint = { day: string; perp_volume: string | null; swap_volume: string | null; perp_reference_capture: string | null; swap_reference_capture: string | null; total_reference_capture: string | null; treasury_change: string | null; coverage: string; reason: string };
export type VariationalBusinessData = { reference_rate: string; reference_basis: string; reference_note: string; allocation_basis: string; series: VariationalBusinessPoint[] };
export function dexSections(id: DexId) {
  if (id === "variational") return [
    { slug: "", zh: "平台总览", en: "Overview" }, { slug: "treasury", zh: "协议金库", en: "Treasury" },
    { slug: "markets", zh: "市场", en: "Markets" }, { slug: "listings", zh: "上市追踪", en: "Listings" },
    { slug: "olp", zh: "OLP 监视器（数据回溯中）", en: "OLP Monitor (Backfilling)" }, { slug: "data-health", zh: "数据与健康", en: "Data Health" },
  ];
  return [{ slug: "", zh: "回购总览", en: "Buybacks" },
    ...(id === "hyperliquid" ? [{ slug: "executions", zh: "逐笔成交", en: "Executions" }] : [])];
}
