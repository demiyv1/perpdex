"use client";

import type { PointerEvent as ReactPointerEvent } from "react";
import type { BuybackChartEvent } from "@/lib/buyback-chart-events";
import { formatDecimal } from "@/lib/formatDecimal";
import { useLanguage } from "./Language";

export type DailyChartTooltipRow = {
  label: string;
  value: string | null | undefined;
  unit: string;
  color: string;
  estimated?: boolean;
};

export function chartPointerIndex(
  event: ReactPointerEvent<SVGSVGElement>,
  viewWidth: number,
  plotLeft: number,
  plotRight: number,
  pointCount: number,
): number | null {
  if (pointCount === 0) return null;
  const bounds = event.currentTarget.getBoundingClientRect();
  if (bounds.width <= 0) return null;
  const pointerX = ((event.clientX - bounds.left) / bounds.width) * viewWidth;
  const ratio = Math.min(1, Math.max(0, (pointerX - plotLeft) / Math.max(1, plotRight - plotLeft)));
  return Math.round(ratio * Math.max(0, pointCount - 1));
}

export function DailyChartTooltip({ day, index, count, rows, events = [], onPointerEnter, onPointerLeave }: {
  day: string;
  index: number;
  count: number;
  rows: DailyChartTooltipRow[];
  events?: BuybackChartEvent[];
  onPointerEnter?: () => void;
  onPointerLeave?: () => void;
}) {
  const { locale, pick } = useLanguage();
  const edge = index <= Math.max(1, Math.floor(count * 0.2))
    ? "left"
    : index >= Math.max(0, Math.ceil(count * 0.8) - 1)
      ? "right"
      : "center";
  const position = count <= 1 ? 50 : (index / (count - 1)) * 100;

  return <div
    className={`daily-chart-tooltip${events.length ? " has-events" : ""}`}
    data-edge={edge}
    style={edge === "center" ? { left: `${position}%` } : undefined}
    role={events.length ? "dialog" : "tooltip"}
    aria-label={events.length ? pick(`${day} 回购数据与事件说明`, `${day} buyback data and event details`) : undefined}
    onPointerEnter={onPointerEnter}
    onPointerLeave={onPointerLeave}
  >
    <header><span>{pick("当日数据", "Daily data")}</span><strong>{day} UTC</strong></header>
    <ul>
      {rows.map((row) => <li key={row.label}>
        <span><i style={{ background: row.color }} />{row.label}</span>
        <strong className={row.value == null ? "is-na" : undefined}>
          {row.value == null ? pick("N/A · 当日无数据", "N/A · no data for this day") : <>{row.estimated ? "≈ " : ""}{formatDecimal(row.value)} <small>{row.unit}</small></>}
        </strong>
      </li>)}
    </ul>
    {events.length > 0 && <div className="daily-chart-events">
      {events.map((event) => <article key={event.id}>
        <div className="daily-chart-event-heading">
          <span>{event.protocol === "hyperliquid" ? "Hyperliquid" : event.protocol}</span>
          <small data-level={event.evidenceLevel}>{event.evidenceLevel === "confirmed" ? pick("已确认", "Confirmed") : pick("背景关联", "Contextual")}</small>
        </div>
        <strong>{locale === "zh" ? event.titleZh : event.titleEn}</strong>
        <p>{locale === "zh" ? event.descriptionZh : event.descriptionEn}</p>
        <div className="daily-chart-event-sources">
          <span>{pick("来源", "Sources")}</span>
          {event.sources.map((source) => <a key={source.url} href={source.url} target="_blank" rel="noreferrer">
            {locale === "zh" ? source.nameZh : source.nameEn} ↗
          </a>)}
        </div>
      </article>)}
    </div>}
  </div>;
}
