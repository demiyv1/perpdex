"use client";

import { useEffect, useRef, useState } from "react";
import { matchBuybackChartEvents } from "@/lib/buyback-chart-events";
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

function compact(value: number, locale: "zh" | "en") {
  return Intl.NumberFormat(locale === "zh" ? "zh-CN" : "en-US", { notation: "compact", maximumFractionDigits: 1 }).format(value);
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
  const { locale, pick } = useLanguage();
  const { ref, width } = useChartWidth();
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const selectedIndex = useRef<number | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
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
  const eventsByIndex = days.map((day) => {
    const eventIds = new Set<string>();
    return rows.flatMap((row) => matchBuybackChartEvents(row.id, day)).filter((event) => {
      if (eventIds.has(event.id)) return false;
      eventIds.add(event.id);
      return true;
    });
  });
  const eventMarkers = chartRows.flatMap((row) => row.values.flatMap((value, index) => {
    if (value == null) return [];
    const events = matchBuybackChartEvents(row.id, days[index]);
    if (!events.length) return [];
    return [{ protocol: row.id, index, value, events }];
  }));
  const cancelHide = () => {
    if (hideTimer.current != null) clearTimeout(hideTimer.current);
    hideTimer.current = null;
  };
  const deferHide = () => {
    cancelHide();
    hideTimer.current = setTimeout(() => setActiveIndex(selectedIndex.current), 500);
  };
  useEffect(() => () => {
    if (hideTimer.current != null) clearTimeout(hideTimer.current);
  }, []);
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-comparison-legend">{chartRows.map(row => <span key={row.id}><i style={{ background: colors[row.id] }} />{row.name} · {row.unit}</span>)}</div>
    <div className="daily-chart-stage">
    <svg
      className="interactive-daily-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      tabIndex={days.length ? 0 : -1}
      aria-label={pick("各平台每 10 亿美元成交额产生的回购或参考价值；悬停或使用左右方向键查看当日数据", "Buyback or reference value per USD 1B traded across protocols; hover or use the arrow keys to inspect daily data")}
      onPointerMove={(event) => { cancelHide(); setActiveIndex(chartPointerIndex(event, width, left, right, days.length)); }}
      onPointerLeave={deferHide}
      onPointerDown={(event) => {
        const index = chartPointerIndex(event, width, left, right, days.length);
        setActiveIndex(index);
        if (event.pointerType !== "mouse") selectedIndex.current = index;
      }}
      onFocus={() => setActiveIndex((current) => current ?? Math.max(0, days.length - 1))}
      onBlur={(event) => {
        const nextTarget = event.relatedTarget;
        if (nextTarget instanceof Node && event.currentTarget.parentElement?.contains(nextTarget)) return;
        setActiveIndex(selectedIndex.current);
      }}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        setActiveIndex((current) => Math.min(days.length - 1, Math.max(0, (current ?? days.length - 1) + (event.key === "ArrowRight" ? 1 : -1))));
      }}
    >
      {[0, .5, 1].map(step => {
        const value = minValue + span * step;
        return <g key={step}><line x1={left} x2={right} y1={y(value)} y2={y(value)} stroke="#343944" strokeDasharray="3 6" /><text x={left - 8} y={y(value) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(value, locale)}</text></g>;
      })}
      {minValue < 0 && maxValue > 0 && <line x1={left} x2={right} y1={y(0)} y2={y(0)} stroke="#758195" strokeWidth="1" />}
      {chartRows.map(row => <path key={row.id} d={path(row.values, x, y)} fill="none" stroke={colors[row.id]} strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />)}
      {activeIndex != null && <line className="chart-active-guide" x1={x(activeIndex)} x2={x(activeIndex)} y1={top} y2={bottom} stroke="#aeb9ca" strokeDasharray="3 4" />}
      {chartRows.flatMap(row => row.values.map((value, index) => value == null ? null : <circle key={`${row.id}-${days[index]}`} cx={x(index)} cy={y(value)} r={activeIndex === index ? "4" : "2.2"} fill={colors[row.id]} stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />))}
      {eventMarkers.map((marker) => {
        const markerY = Math.max(top + 9, y(marker.value) - 13);
        const label = marker.events.map((event) => locale === "zh" ? event.titleZh : event.titleEn).join("；");
        return <g
          key={`${marker.protocol}-${days[marker.index]}`}
          className="buyback-event-marker"
          role="button"
          tabIndex={0}
          aria-label={pick(`${marker.protocol} ${days[marker.index]}：${label}`, `${marker.protocol} ${days[marker.index]}: ${label}`)}
          aria-haspopup="dialog"
          onPointerEnter={() => { cancelHide(); setActiveIndex(marker.index); }}
          onPointerLeave={deferHide}
          onFocus={() => { cancelHide(); setActiveIndex(marker.index); selectedIndex.current = marker.index; }}
          onBlur={deferHide}
          onClick={(event) => { event.stopPropagation(); setActiveIndex(marker.index); selectedIndex.current = marker.index; }}
          onKeyDown={(event) => {
            if (event.key !== "Enter" && event.key !== " ") return;
            event.preventDefault();
            setActiveIndex(marker.index);
            selectedIndex.current = marker.index;
          }}
        >
          <circle cx={x(marker.index)} cy={markerY} r="7" />
          <text x={x(marker.index)} y={markerY + 3.2} textAnchor="middle">i</text>
        </g>;
      })}
      {indexes(days.length).map(index => <text key={index} x={x(index)} y={height - 9} textAnchor="middle" fill="#8f99aa" fontSize="10">{days[index]?.slice(5)}</text>)}
      {!values.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待同日成交额与价值捕获数据", "Awaiting aligned daily volume and value-capture data")}</text>}
    </svg>
    {activeIndex != null && days[activeIndex] && <DailyChartTooltip
      day={days[activeIndex]}
      index={activeIndex}
      count={days.length}
      rows={rows.map(row => ({ label: row.name, value: row.rawValues[activeIndex], unit: `${row.unit} / 1B USD`, color: colors[row.id], estimated: row.estimated[activeIndex] }))}
      events={eventsByIndex[activeIndex]}
      onPointerEnter={cancelHide}
      onPointerLeave={deferHide}
    />}
    </div>
  </div>;
}

export function VariationalBusinessTrend({ data }: { data: VariationalBusinessData | null }) {
  const { locale, pick } = useLanguage();
  const { ref, width } = useChartWidth();
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const allPoints = data?.series ?? [];
  const firstObservedIndex = allPoints.findIndex(point =>
    point.perp_volume != null
    || point.swap_volume != null
    || (point.treasury_income ?? point.reference_buyback) != null
    || point.income_per_billion != null,
  );
  const points = firstObservedIndex < 0 ? allPoints : allPoints.slice(firstObservedIndex);
  const perpVolume = points.map(point => numberOrNull(point.perp_volume));
  const swapVolume = points.map(point => numberOrNull(point.swap_volume));
  const treasuryIncome = points.map(point => numberOrNull(point.treasury_income ?? point.reference_buyback));
  const incomePerBillion = points.map(point => numberOrNull(point.income_per_billion));
  const totalVolume = points.map((_, index) => (
    perpVolume[index] == null || swapVolume[index] == null
      ? null
      : perpVolume[index] + swapVolume[index]
  ));
  const volumes = totalVolume.filter((value): value is number => value != null);
  const incomes = treasuryIncome.filter((value): value is number => value != null);
  const normalized = incomePerBillion.filter((value): value is number => value != null);
  const maxVolume = Math.max(1, ...volumes);
  const maxIncome = Math.max(1, ...incomes);
  const maxNormalized = Math.max(1, ...normalized);
  const height = 454;
  const left = 62;
  const right = width - 18;
  const volumeTop = 38, volumeBottom = 206;
  const treasuryTop = 252, treasuryBottom = 316;
  const efficiencyTop = 362, efficiencyBottom = 414;
  const step = (right - left) / Math.max(1, points.length);
  const x = (index: number) => left + (index + .5) * step;
  const barWidth = Math.max(2, Math.min(13, step * .68));
  const yVolume = (value: number) => volumeBottom - value / maxVolume * (volumeBottom - volumeTop);
  const yIncome = (value: number) => treasuryBottom - value / maxIncome * (treasuryBottom - treasuryTop);
  const yNormalized = (value: number) => efficiencyBottom - value / maxNormalized * (efficiencyBottom - efficiencyTop);
  const volumeDays = totalVolume.filter(value => value != null).length;
  const treasuryDays = treasuryIncome.filter(value => value != null).length;
  const alignedDays = points.filter((_, index) => totalVolume[index] != null && treasuryIncome[index] != null).length;
  const legend = [
    { key: "perp-volume", label: pick("Perp 成交额", "Perp volume"), color: "#77a8ff", shape: "bar" },
    { key: "swap-volume", label: pick("Swap 成交额", "Swap volume"), color: "#58cfc1", shape: "bar" },
    { key: "treasury-income", label: pick("金库正向余额增量（实验）", "Positive treasury balance change (experimental)"), color: "#d58fff", shape: "bar" },
    { key: "income-per-billion", label: pick("每 1B 成交额对应增量", "Change per USD 1B traded"), color: "#f4bc69", shape: "line" },
  ];
  const panelGrid = (top: number, bottom: number, maximum: number) => [0, .5, 1].map(ratio => {
    const y = bottom - ratio * (bottom - top);
    return <g key={ratio}>
      <line x1={left} x2={right} y1={y} y2={y} stroke="#343944" strokeDasharray="3 6" />
      <text x={left - 8} y={y + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(maximum * ratio, locale)}</text>
    </g>;
  });
  return <div ref={ref} className="value-comparison-chart">
    <div className="value-chart-coverage">
      <span><b>{volumeDays}</b> {pick("个成交结构日", "volume-mix days")}</span>
      <span><b>{treasuryDays}</b> {pick("个金库增量日", "treasury-change days")}</span>
      <span><b>{alignedDays}</b> {pick("个同日可比样本", "aligned daily samples")}</span>
    </div>
    <div className="value-comparison-legend">{legend.map(row => <span key={row.key}><i className={`legend-${row.shape}`} style={{ background: row.color }} />{row.label}</span>)}</div>
    <div className="daily-chart-stage">
    <svg
      className="interactive-daily-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      tabIndex={points.length ? 0 : -1}
      aria-label={pick("Variational Perp 与 Swap 成交结构、金库正向余额增量和每 10 亿美元成交额对应增量的共享时间轴图表；悬停或使用左右方向键查看当日数据", "Shared-timeline chart of Variational Perp and Swap volume mix, positive treasury balance change, and change per USD 1B traded; hover or use the arrow keys to inspect daily data")}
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
      <text x={left} y={20} fill="#c5cedc" fontSize="10" fontWeight="600">{pick("成交结构", "VOLUME MIX")}</text>
      <text x={right} y={20} textAnchor="end" fill="#8f99aa" fontSize="9">USD · {pick("堆叠柱", "stacked")}</text>
      {panelGrid(volumeTop, volumeBottom, maxVolume)}
      {points.map((point, index) => {
        const perp = perpVolume[index], swap = swapVolume[index];
        if (perp == null || swap == null) return <line key={`volume-missing-${point.day}`} x1={x(index) - 2} x2={x(index) + 2} y1={volumeBottom} y2={volumeBottom} stroke="#687386" strokeWidth="2" />;
        const perpTop = yVolume(perp);
        const totalTop = yVolume(perp + swap);
        return <g key={`volume-${point.day}`}>
          <rect x={x(index) - barWidth / 2} y={perpTop} width={barWidth} height={volumeBottom - perpTop} rx="1" fill="#77a8ff" opacity={activeIndex === index ? 1 : .78} />
          <rect x={x(index) - barWidth / 2} y={totalTop} width={barWidth} height={perpTop - totalTop} rx="1" fill="#58cfc1" opacity={activeIndex === index ? 1 : .88} />
        </g>;
      })}

      <text x={left} y={235} fill="#c5cedc" fontSize="10" fontWeight="600">{pick("金库正向余额增量（实验）", "POSITIVE TREASURY CHANGE (EXPERIMENTAL)")}</text>
      <text x={right} y={235} textAnchor="end" fill="#8f99aa" fontSize="9">USDC</text>
      {panelGrid(treasuryTop, treasuryBottom, maxIncome)}
      {points.map((point, index) => {
        const value = treasuryIncome[index];
        if (value == null) return <line key={`income-missing-${point.day}`} x1={x(index) - 2} x2={x(index) + 2} y1={treasuryBottom} y2={treasuryBottom} stroke="#687386" strokeWidth="2" />;
        const top = yIncome(value);
        return <rect key={`income-${point.day}`} x={x(index) - barWidth / 2} y={top} width={barWidth} height={treasuryBottom - top} rx="1" fill="#d58fff" opacity={activeIndex === index ? 1 : .78} />;
      })}

      <text x={left} y={345} fill="#c5cedc" fontSize="10" fontWeight="600">{pick("每 1B 成交额对应增量", "CHANGE PER USD 1B TRADED")}</text>
      <text x={right} y={345} textAnchor="end" fill="#8f99aa" fontSize="9">USDC / 1B USD</text>
      {panelGrid(efficiencyTop, efficiencyBottom, maxNormalized)}
      <path d={path(incomePerBillion, x, yNormalized)} fill="none" stroke="#f4bc69" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
      {incomePerBillion.map((value, index) => value == null
        ? <line key={`efficiency-missing-${points[index]?.day}`} x1={x(index) - 2} x2={x(index) + 2} y1={efficiencyBottom} y2={efficiencyBottom} stroke="#687386" strokeWidth="2" />
        : <circle key={`efficiency-${points[index]?.day}`} cx={x(index)} cy={yNormalized(value)} r={activeIndex === index ? "4" : "2.2"} fill="#f4bc69" stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />)}
      {activeIndex != null && <line className="chart-active-guide" x1={x(activeIndex)} x2={x(activeIndex)} y1={volumeTop} y2={efficiencyBottom} stroke="#aeb9ca" strokeDasharray="3 4" />}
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
        { label: pick("每 1B 成交额对应增量", "Change per USD 1B traded"), value: points[activeIndex].income_per_billion, unit: "USDC / 1B USD", color: "#f4bc69" },
      ]}
    />}
    </div>
  </div>;
}
