"use client";

import { useEffect, useRef, useState } from "react";
import type { CapturePlatform, VariationalBusinessData } from "@/lib/dex";
import { useLanguage } from "./Language";

const colors: Record<string, string> = {
  hyperliquid: "#c9f66b",
  aster: "#e8bf80",
  lighter: "#c4cedd",
  variational: "#8aa8ff",
};

function numberOrNull(value: string | null | undefined) {
  if (value == null) return null;
  const result = Number(value);
  return Number.isFinite(result) ? result : null;
}

function compact(value: number) {
  return Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function path(values: Array<number | null>, x: (index: number) => number, y: (value: number) => number) {
  let open = false;
  return values.map((value, index) => {
    if (value == null) { open = false; return ""; }
    const command = open ? "L" : "M";
    open = true;
    return `${command}${x(index)},${y(value)}`;
  }).join(" ");
}

function useChartWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(320, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return { ref, width };
}

function indexes(length: number) {
  const count = Math.min(5, length);
  if (length <= 1) return Array.from({ length }, (_, index) => index);
  return Array.from({ length: count }, (_, index) =>
    Math.round(index * (length - 1) / Math.max(1, count - 1)),
  );
}

export function PerBillionComparisonTrend({ platforms }: { platforms: CapturePlatform[] }) {
  const { pick } = useLanguage();
  const { ref, width } = useChartWidth();
  const days = platforms.find(platform => platform.series.length)?.series.map(point => point.day) ?? [];
  const rows = platforms.map(platform => ({
    id: platform.id,
    name: platform.id[0].toUpperCase() + platform.id.slice(1),
    unit: platform.unit,
    values: platform.series.map(point => numberOrNull(point.per_billion)),
  }));
  const values = rows.flatMap(row => row.values).filter((value): value is number => value != null);
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(1, ...values);
  const span = Math.max(1, maxValue - minValue);
  const height = 300, left = 58, right = width - 20, top = 22, bottom = height - 38;
  const x = (index: number) => left + index * ((right - left) / Math.max(1, days.length - 1));
  const y = (value: number) => bottom - (value - minValue) / span * (bottom - top);
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-comparison-legend">{rows.map(row => <span key={row.id}><i style={{ background: colors[row.id] }} />{row.name} · {row.unit}</span>)}</div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={pick("各平台每 10 亿美元成交额产生的回购或参考价值", "Buyback or reference value per USD 1B traded across protocols")}>
      {[0, .5, 1].map(step => {
        const value = minValue + span * step;
        return <g key={step}><line x1={left} x2={right} y1={y(value)} y2={y(value)} stroke="#343944" strokeDasharray="3 6" /><text x={left - 8} y={y(value) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(value)}</text></g>;
      })}
      {minValue < 0 && maxValue > 0 && <line x1={left} x2={right} y1={y(0)} y2={y(0)} stroke="#758195" strokeWidth="1" />}
      {rows.map(row => <path key={row.id} d={path(row.values, x, y)} fill="none" stroke={colors[row.id]} strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />)}
      {rows.flatMap(row => row.values.map((value, index) => value == null ? null : <circle key={`${row.id}-${days[index]}`} cx={x(index)} cy={y(value)} r="2.2" fill={colors[row.id]}><title>{days[index]} · {row.name}: {value.toLocaleString()} {row.unit} / 1B USD</title></circle>))}
      {indexes(days.length).map(index => <text key={index} x={x(index)} y={height - 9} textAnchor="middle" fill="#8f99aa" fontSize="10">{days[index]?.slice(5)}</text>)}
      {!values.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待同日成交额与价值捕获数据", "Awaiting aligned daily volume and value-capture data")}</text>}
    </svg>
  </div>;
}

export function VariationalBusinessTrend({ data }: { data: VariationalBusinessData | null }) {
  const { pick } = useLanguage();
  const { ref, width } = useChartWidth();
  const points = data?.series ?? [];
  const perpVolume = points.map(point => numberOrNull(point.perp_volume));
  const swapVolume = points.map(point => numberOrNull(point.swap_volume));
  const perpCapture = points.map(point => numberOrNull(point.perp_reference_capture));
  const swapCapture = points.map(point => numberOrNull(point.swap_reference_capture));
  const volumes = [...perpVolume, ...swapVolume].filter((value): value is number => value != null);
  const captures = [...perpCapture, ...swapCapture].filter((value): value is number => value != null);
  const maxVolume = Math.max(1, ...volumes);
  const maxCapture = Math.max(1, ...captures);
  const height = 300, left = 58, right = width - 58, top = 22, bottom = height - 38;
  const x = (index: number) => left + index * ((right - left) / Math.max(1, points.length - 1));
  const yVolume = (value: number) => bottom - value / maxVolume * (bottom - top);
  const yCapture = (value: number) => bottom - value / maxCapture * (bottom - top);
  const series = [
    { key: "perp-volume", label: pick("Perp 成交额", "Perp volume"), values: perpVolume, color: "#77a8ff", y: yVolume, dash: undefined },
    { key: "swap-volume", label: pick("Swap 成交额", "Swap volume"), values: swapVolume, color: "#58cfc1", y: yVolume, dash: undefined },
    { key: "perp-capture", label: pick("Perp 参考价值", "Perp reference value"), values: perpCapture, color: "#e8bf80", y: yCapture, dash: "7 5" },
    { key: "swap-capture", label: pick("Swap 参考价值", "Swap reference value"), values: swapCapture, color: "#d58fff", y: yCapture, dash: "7 5" },
  ];
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-comparison-legend">{series.map(row => <span key={row.key}><i style={{ background: row.color }} />{row.label}</span>)}</div>
    <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={pick("Variational Perp 与 Swap 每日成交额和参考价值", "Variational daily Perp and Swap volume and reference value")}>
      {[0, .5, 1].map(step => <g key={step}><line x1={left} x2={right} y1={bottom - step * (bottom - top)} y2={bottom - step * (bottom - top)} stroke="#343944" strokeDasharray="3 6" /><text x={left - 8} y={bottom - step * (bottom - top) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(maxVolume * step)}</text><text x={right + 8} y={bottom - step * (bottom - top) + 4} textAnchor="start" fill="#8f99aa" fontSize="10">{compact(maxCapture * step)}</text></g>)}
      {series.map(row => <path key={row.key} d={path(row.values, x, row.y)} fill="none" stroke={row.color} strokeWidth="2.2" strokeDasharray={row.dash} strokeLinecap="round" strokeLinejoin="round" />)}
      {indexes(points.length).map(index => <text key={index} x={x(index)} y={height - 9} textAnchor="middle" fill="#8f99aa" fontSize="10">{points[index]?.day.slice(5)}</text>)}
      {!volumes.length && !captures.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待 Variational 业务分拆日快照", "Awaiting Variational business-split daily snapshots")}</text>}
    </svg>
  </div>;
}
