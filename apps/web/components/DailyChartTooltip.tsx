"use client";

import type { PointerEvent as ReactPointerEvent } from "react";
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

export function DailyChartTooltip({ day, index, count, rows }: {
  day: string;
  index: number;
  count: number;
  rows: DailyChartTooltipRow[];
}) {
  const { pick } = useLanguage();
  const edge = index <= Math.max(1, Math.floor(count * 0.2))
    ? "left"
    : index >= Math.max(0, Math.ceil(count * 0.8) - 1)
      ? "right"
      : "center";
  const position = count <= 1 ? 50 : (index / (count - 1)) * 100;

  return <div
    className="daily-chart-tooltip"
    data-edge={edge}
    style={edge === "center" ? { left: `${position}%` } : undefined}
    role="tooltip"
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
  </div>;
}
