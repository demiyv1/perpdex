"use client";

import { useEffect, useRef, useState } from "react";
import type { CapturePlatform, VariationalBusinessData } from "@/lib/dex";
import { chartPointerIndex, DailyChartTooltip } from "./DailyChartTooltip";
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
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const days = Array.from(new Set(platforms.flatMap(platform => platform.series.map(point => point.day)))).sort();
  const rows = platforms.map(platform => ({
    id: platform.id,
    name: platform.id[0].toUpperCase() + platform.id.slice(1),
    unit: platform.unit,
    rawValues: (() => {
      const byDay = new Map(platform.series.map(point => [point.day, point.per_billion]));
      return days.map(day => byDay.get(day) ?? null);
    })(),
    estimated: (() => {
      const byDay = new Map(platform.series.map(point => [point.day, point.estimated]));
      return days.map(day => byDay.get(day) ?? false);
    })(),
  }));
  const chartRows = rows.map(row => ({ ...row, values: row.rawValues.map(numberOrNull) }));
  const values = chartRows.flatMap(row => row.values).filter((value): value is number => value != null);
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(1, ...values);
  const span = Math.max(1, maxValue - minValue);
  const height = 300, left = 58, right = width - 20, top = 22, bottom = height - 38;
  const x = (index: number) => left + index * ((right - left) / Math.max(1, days.length - 1));
  const y = (value: number) => bottom - (value - minValue) / span * (bottom - top);
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-comparison-legend">{chartRows.map(row => <span key={row.id}><i style={{ background: colors[row.id] }} />{row.name} · {row.unit}</span>)}</div>
    <div className="daily-chart-stage">
    <svg
      className="interactive-daily-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      tabIndex={days.length ? 0 : -1}
      aria-label={pick("各平台每 10 亿美元成交额产生的回购或参考价值；悬停或使用左右方向键查看当日数据", "Buyback or reference value per USD 1B traded across protocols; hover or use the arrow keys to inspect daily data")}
      onPointerMove={(event) => setActiveIndex(chartPointerIndex(event, width, left, right, days.length))}
      onPointerLeave={() => setActiveIndex(null)}
      onPointerDown={(event) => setActiveIndex(chartPointerIndex(event, width, left, right, days.length))}
      onFocus={() => setActiveIndex((current) => current ?? Math.max(0, days.length - 1))}
      onBlur={() => setActiveIndex(null)}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        setActiveIndex((current) => Math.min(days.length - 1, Math.max(0, (current ?? days.length - 1) + (event.key === "ArrowRight" ? 1 : -1))));
      }}
    >
      {[0, .5, 1].map(step => {
        const value = minValue + span * step;
        return <g key={step}><line x1={left} x2={right} y1={y(value)} y2={y(value)} stroke="#343944" strokeDasharray="3 6" /><text x={left - 8} y={y(value) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(value)}</text></g>;
      })}
      {minValue < 0 && maxValue > 0 && <line x1={left} x2={right} y1={y(0)} y2={y(0)} stroke="#758195" strokeWidth="1" />}
      {chartRows.map(row => <path key={row.id} d={path(row.values, x, y)} fill="none" stroke={colors[row.id]} strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />)}
      {activeIndex != null && <line className="chart-active-guide" x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={bottom} stroke="#aeb9ca" strokeDasharray="3 4" />}
      {chartRows.flatMap(row => row.values.map((value, index) => value == null ? null : <circle key={`${row.id}-${days[index]}`} cx={x(index)} cy={y(value)} r={activeIndex === index ? "4" : "2.2"} fill={colors[row.id]} stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />))}
      {indexes(days.length).map(index => <text key={index} x={x(index)} y={height - 9} textAnchor="middle" fill="#8f99aa" fontSize="10">{days[index]?.slice(5)}</text>)}
      {!values.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待同日成交额与价值捕获数据", "Awaiting aligned daily volume and value-capture data")}</text>}
    </svg>
    {activeIndex != null && days[activeIndex] && <DailyChartTooltip
      day={days[activeIndex]}
      index={activeIndex}
      count={days.length}
      rows={rows.map(row => ({ label: row.name, value: row.rawValues[activeIndex], unit: `${row.unit} / 1B USD`, color: colors[row.id], estimated: row.estimated[activeIndex] }))}
    />}
    </div>
  </div>;
}

export function VariationalBusinessTrend({ data }: { data: VariationalBusinessData | null }) {
  const { pick } = useLanguage();
  const { ref, width } = useChartWidth();
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const points = data?.series ?? [];
  const perpVolume = points.map(point => numberOrNull(point.perp_volume));
  const swapVolume = points.map(point => numberOrNull(point.swap_volume));
  const treasuryIncome = points.map(point => numberOrNull(point.treasury_income ?? point.reference_buyback));
  const incomePerBillion = points.map(point => numberOrNull(point.income_per_billion));
  const volumes = [...perpVolume, ...swapVolume].filter((value): value is number => value != null);
  const incomes = treasuryIncome.filter((value): value is number => value != null);
  const normalized = incomePerBillion.filter((value): value is number => value != null);
  const maxVolume = Math.max(1, ...volumes);
  const maxIncome = Math.max(1, ...incomes);
  const maxNormalized = Math.max(1, ...normalized);
  const height = 320, left = 58, right = width - 102, top = 30, bottom = height - 38;
  const x = (index: number) => left + index * ((right - left) / Math.max(1, points.length - 1));
  const yVolume = (value: number) => bottom - value / maxVolume * (bottom - top);
  const yIncome = (value: number) => bottom - value / maxIncome * (bottom - top);
  const yNormalized = (value: number) => bottom - value / maxNormalized * (bottom - top);
  const series = [
    { key: "perp-volume", label: pick("Perp 成交额 · USD", "Perp volume · USD"), values: perpVolume, color: "#77a8ff", y: yVolume, dash: undefined },
    { key: "swap-volume", label: pick("Swap 成交额 · USD", "Swap volume · USD"), values: swapVolume, color: "#58cfc1", y: yVolume, dash: undefined },
    { key: "treasury-income", label: pick("金库正向余额增量（实验）· USDC", "Positive treasury balance change (experimental) · USDC"), values: treasuryIncome, color: "#d58fff", y: yIncome, dash: "7 5" },
    { key: "income-per-billion", label: pick("每 1B 成交额余额增量 · USDC", "Balance change per USD 1B traded · USDC"), values: incomePerBillion, color: "#f4bc69", y: yNormalized, dash: "2 5" },
  ];
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-comparison-legend">{series.map(row => <span key={row.key}><i style={{ background: row.color }} />{row.label}</span>)}</div>
    <div className="daily-chart-stage">
    <svg
      className="interactive-daily-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      tabIndex={points.length ? 0 : -1}
      aria-label={pick("Variational Perp 与 Swap 成交额、金库正向余额增量和每 10 亿美元成交额余额增量的 90 天曲线；悬停或使用左右方向键查看当日数据", "90-day Variational Perp and Swap volume, positive treasury balance change, and balance change per USD 1B traded; hover or use the arrow keys to inspect daily data")}
      onPointerMove={(event) => setActiveIndex(chartPointerIndex(event, width, left, right, points.length))}
      onPointerLeave={() => setActiveIndex(null)}
      onPointerDown={(event) => setActiveIndex(chartPointerIndex(event, width, left, right, points.length))}
      onFocus={() => setActiveIndex((current) => current ?? Math.max(0, points.length - 1))}
      onBlur={() => setActiveIndex(null)}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        setActiveIndex((current) => Math.min(points.length - 1, Math.max(0, (current ?? points.length - 1) + (event.key === "ArrowRight" ? 1 : -1))));
      }}
    >
      <text x={left} y={14} fill="#77a8ff" fontSize="9">{pick("左轴：成交额 USD", "Left: volume USD")}</text>
      <text x={right} y={14} textAnchor="end" fill="#d58fff" fontSize="9">{pick("右轴：余额增量 USDC", "Right: balance change USDC")}</text>
      <text x={width - 4} y={14} textAnchor="end" fill="#f4bc69" fontSize="9">{pick("外轴：USDC / 1B", "Outer: USDC / 1B")}</text>
      {[0, .5, 1].map(step => <g key={step}><line x1={left} x2={right} y1={bottom - step * (bottom - top)} y2={bottom - step * (bottom - top)} stroke="#343944" strokeDasharray="3 6" /><text x={left - 8} y={bottom - step * (bottom - top) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(maxVolume * step)}</text><text x={right + 7} y={bottom - step * (bottom - top) + 4} textAnchor="start" fill="#d58fff" fontSize="9">{compact(maxIncome * step)}</text><text x={width - 4} y={bottom - step * (bottom - top) + 4} textAnchor="end" fill="#f4bc69" fontSize="9">{compact(maxNormalized * step)}</text></g>)}
      {series.map(row => <path key={row.key} d={path(row.values, x, row.y)} fill="none" stroke={row.color} strokeWidth="2.2" strokeDasharray={row.dash} strokeLinecap="round" strokeLinejoin="round" />)}
      {activeIndex != null && <line className="chart-active-guide" x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={bottom} stroke="#aeb9ca" strokeDasharray="3 4" />}
      {series.flatMap(row => row.values.map((value, index) => value == null ? null : <circle key={`${row.key}-${points[index]?.day}`} cx={x(index)} cy={row.y(value)} r={activeIndex === index ? "4" : "2"} fill={row.color} stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />))}
      {indexes(points.length).map(index => <text key={index} x={x(index)} y={height - 9} textAnchor="middle" fill="#8f99aa" fontSize="10">{points[index]?.day.slice(5)}</text>)}
      {!volumes.length && !incomes.length && !normalized.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待 Variational 业务分拆与金库日快照", "Awaiting Variational business-split and treasury daily snapshots")}</text>}
    </svg>
    {activeIndex != null && points[activeIndex] && <DailyChartTooltip
      day={points[activeIndex].day}
      index={activeIndex}
      count={points.length}
      rows={[
        { label: pick("Perp 成交额", "Perp volume"), value: points[activeIndex].perp_volume, unit: "USD", color: "#77a8ff" },
        { label: pick("Swap 成交额", "Swap volume"), value: points[activeIndex].swap_volume, unit: "USD", color: "#58cfc1" },
        { label: pick("金库正向余额增量（实验）", "Positive treasury balance change (experimental)"), value: points[activeIndex].treasury_income ?? points[activeIndex].reference_buyback, unit: "USDC", color: "#d58fff" },
        { label: pick("每 1B 成交额余额增量", "Balance change per USD 1B traded"), value: points[activeIndex].income_per_billion, unit: "USDC / 1B USD", color: "#f4bc69" },
      ]}
    />}
    </div>
  </div>;
}
