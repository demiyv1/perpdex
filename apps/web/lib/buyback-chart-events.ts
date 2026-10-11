export type BuybackChartEventType =
  | "revenue_distribution"
  | "buyback_execution"
  | "mechanism_change"
  | "other";

export type BuybackChartEventEvidenceLevel = "confirmed" | "contextual";

export type BuybackChartEventSource = {
  nameZh: string;
  nameEn: string;
  url: string;
};

export type BuybackChartEvent = {
  id: string;
  protocol: string;
  dateUTC: string;
  type: BuybackChartEventType;
  titleZh: string;
  titleEn: string;
  descriptionZh: string;
  descriptionEn: string;
  sources: BuybackChartEventSource[];
  evidenceLevel: BuybackChartEventEvidenceLevel;
  enabled: boolean;
};

export const buybackChartEvents: readonly BuybackChartEvent[] = [
  {
    id: "hyperliquid-aqav2-2026-10-04",
    protocol: "hyperliquid",
    dateUTC: "2026-10-04",
    type: "revenue_distribution",
    titleZh: "AQAv2 首次储备收益分配",
    titleEn: "First AQAv2 Reserve Yield Distribution",
    descriptionZh:
      "Hyperliquid 首次通过 AQAv2 机制，向 Assistance Fund 划入约 1,458 万 USDC 的储备收益。该收益来源独立于常规交易手续费，为 HYPE 回购提供了新增资金来源。资金划入金额不等于当天实际回购金额。",
    descriptionEn:
      "Hyperliquid made its first AQAv2 reserve-yield distribution of approximately 14.58 million USDC to the Assistance Fund. This yield is separate from regular trading fees and provided an additional funding source for HYPE buybacks. The amount transferred is not the amount of HYPE actually repurchased that day.",
    sources: [
      {
        nameZh: "Hyperliquid 官方 AQAv2 公告",
        nameEn: "Hyperliquid official AQAv2 announcement",
        url: "https://t.me/hyperliquid_announcements/552",
      },
    ],
    evidenceLevel: "confirmed",
    enabled: true,
  },
  {
    id: "hyperliquid-aqav2-2026-10-05",
    protocol: "hyperliquid",
    dateUTC: "2026-10-05",
    type: "buyback_execution",
    titleZh: "AQAv2 收益分配后的持续大额回购",
    titleEn: "Elevated Buybacks Following AQAv2 Distribution",
    descriptionZh:
      "在首次 AQAv2 储备收益划入后，Assistance Fund 继续出现大额 HYPE 回购。该日回购峰值与新增收益来源在时间上吻合，但无法将全部回购金额单独归因于 AQAv2。",
    descriptionEn:
      "Following the first AQAv2 reserve-yield distribution, the Assistance Fund continued to execute large HYPE buybacks. The timing of the buyback peak coincides with the new funding source, but the full day’s buyback value cannot be attributed solely to AQAv2.",
    sources: [
      {
        nameZh: "Hyperliquid 官方 AQAv2 公告",
        nameEn: "Hyperliquid official AQAv2 announcement",
        url: "https://t.me/hyperliquid_announcements/552",
      },
      {
        nameZh: "HYPE 回购历史参考",
        nameEn: "HYPE buyback history reference",
        url: "https://askthetape.com/m/hype-buyback-and-burn/",
      },
    ],
    evidenceLevel: "contextual",
    enabled: true,
  },
] as const;

export function validateBuybackChartEvents(events: readonly BuybackChartEvent[]): void {
  const ids = new Set<string>();

  for (const event of events) {
    if (ids.has(event.id)) throw new Error(`Duplicate buyback chart event id: ${event.id}`);
    if (!/^\d{4}-\d{2}-\d{2}$/.test(event.dateUTC)) {
      throw new Error(`Invalid UTC date for buyback chart event ${event.id}: ${event.dateUTC}`);
    }
    ids.add(event.id);
  }
}

export function matchBuybackChartEvents(
  protocol: string,
  dateUTC: string,
  events: readonly BuybackChartEvent[] = buybackChartEvents,
): BuybackChartEvent[] {
  const matched = new Map<string, BuybackChartEvent>();

  for (const event of events) {
    if (!event.enabled || event.protocol !== protocol || event.dateUTC !== dateUTC) continue;
    if (!matched.has(event.id)) matched.set(event.id, event);
  }

  return [...matched.values()];
}

validateBuybackChartEvents(buybackChartEvents);
