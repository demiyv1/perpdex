export const dexes = [
  { id: "hyperliquid", name: "Hyperliquid", symbol: "HYPE", mark: "H", color: "#16836b", zh: "回购支出与逐笔成交证据", en: "Buyback spending & execution evidence", scopeZh: "按成交核算实际回购，保留逐笔记录与每日覆盖。", scopeEn: "Executed buybacks with trade-level records and daily coverage." },
  { id: "variational", name: "Variational", symbol: "VAR", mark: "V", color: "#456bcc", zh: "市场结构与协议金库", en: "Market structure & protocol treasury", scopeZh: "观察市场、协议金库与上市变化；金库余额不计作回购。", scopeEn: "Markets, protocol treasury and listings. Treasury balances are not buybacks." },
  { id: "aster", name: "Aster", symbol: "ASTER", mark: "✳", color: "#95692d", zh: "每日回购与历史记录", en: "Daily buybacks & historical records", scopeZh: "以实际成交聚合回购支出，按 UTC 日期保留来源证据。", scopeEn: "Buyback spending aggregated from executions, with evidence by UTC date." },
  { id: "lighter", name: "Lighter", symbol: "LIT", mark: "L", color: "#525a67", zh: "回购观测与覆盖状态", en: "Buyback tracking & coverage", scopeZh: "仅展示可核验成交；授权缺失期间金额留空。", scopeEn: "Verifiable executions only. Amounts remain empty while access is unavailable." },
] as const;
export type DexId = typeof dexes[number]["id"];
export type CapturePoint = { day: string; capture: string | null; balance: string | null; volume: string | null; per_billion: string | null; coverage: string; run_id: string | null; captured_at: string | null; reason: string; estimated: boolean };
export type CapturePlatform = { id: string; token: string; unit: string; kind: string; source: string; series: CapturePoint[]; available_days: number };
export function dexSections(id: DexId) {
  if (id === "variational") return [
    { slug: "", zh: "平台总览", en: "Overview" }, { slug: "treasury", zh: "协议金库", en: "Treasury" },
    { slug: "markets", zh: "市场", en: "Markets" }, { slug: "listings", zh: "上市追踪", en: "Listings" },
    { slug: "data-health", zh: "数据与健康", en: "Data Health" }, { slug: "history", zh: "每日记录", en: "Daily records" },
  ];
  return [{ slug: "", zh: "回购总览", en: "Buybacks" }, { slug: "history", zh: "每日记录", en: "Daily records" },
    ...(id === "hyperliquid" ? [{ slug: "executions", zh: "逐笔成交", en: "Executions" }] : [])];
}
