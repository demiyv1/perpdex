"use client";

import { useEffect, useRef, useState } from "react";
import { matchBuybackChartEvents } from "@/lib/buyback-chart-events";
import type { CapturePoint } from "@/lib/dex";
import { chartPointerIndex, DailyChartTooltip } from "./DailyChartTooltip";
import { useLanguage } from "./Language";

function compact(value: number, locale: "zh" | "en") {
  return Intl.NumberFormat(locale === "zh" ? "zh-CN" : "en-US", { notation: "compact", maximumFractionDigits: 1 }).format(value);
}

function linePath(values: Array<number | null>, x: (index: number) => number, y: (value: number) => number) {
  const segments: string[] = [];
  let open = false;
  values.forEach((value, index) => {
    if (value == null) { open = false; return; }
    segments.push(`${open ? "L" : "M"}${x(index)},${y(value)}`);
    open = true;
  });
  return segments.join(" ");
}

export function CaptureVolumeTrend({ points, unit, label, accent, protocol, captureLabel: captureLabelOverride }: {
  points: CapturePoint[]; unit: string; label: string; accent: string; protocol: string; captureLabel?: string;
}) {
  const { locale, pick } = useLanguage();
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(720);
  const [activeIndex, setActiveIndex] = useState<number | null>(null);
  const selectedIndex = useRef<number | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(300, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  useEffect(() => () => {
    if (hideTimer.current != null) clearTimeout(hideTimer.current);
  }, []);
  const height = 250;
  const volume = points.map(point => point.volume != null && Number.isFinite(Number(point.volume)) ? Number(point.volume) : null);
  const buyback = points.map(point => point.capture != null && Number.isFinite(Number(point.capture)) ? Number(point.capture) : null);
  const maxVolume = Math.max(1, ...volume.filter((value): value is number => value != null));
  const maxBuyback = Math.max(1, ...buyback.filter((value): value is number => value != null));
  const plotLeft = 54, plotRight = width - 58, plotTop = 22, plotBottom = height - 34;
  const x = (index: number) => plotLeft + index * ((plotRight - plotLeft) / Math.max(1, points.length - 1));
  const yVolume = (value: number) => plotBottom - value / maxVolume * (plotBottom - plotTop);
  const yBuyback = (value: number) => plotBottom - value / maxBuyback * (plotBottom - plotTop);
  const tickCount = Math.min(5, points.length);
  const tickIndexes = points.length <= 1
    ? points.map((_, index) => index)
    : Array.from({ length: tickCount }, (_, index) =>
        Math.round(index * (points.length - 1) / Math.max(1, tickCount - 1)),
      );
  const captureLabel = captureLabelOverride ?? pick("每日回购金额", "Daily buyback");
  const eventsByIndex = points.map((point) => matchBuybackChartEvents(protocol, point.day));
  const cancelHide = () => {
    if (hideTimer.current != null) clearTimeout(hideTimer.current);
    hideTimer.current = null;
  };
  const deferHide = () => {
    cancelHide();
    hideTimer.current = setTimeout(() => setActiveIndex(selectedIndex.current), 500);
  };
  return <div ref={ref} className="capture-volume-trend">
    <div className="capture-volume-legend"><span><i style={{ background: "#77a8ff" }} />{pick("24H 成交额", "24H volume")} · USD</span><span><i style={{ background: accent }} />{captureLabel} · {unit}</span></div>
    <div className="daily-chart-stage">
    <svg
      className="interactive-daily-chart"
      viewBox={`0 0 ${width} ${height}`}
      role="img"
      tabIndex={points.length ? 0 : -1}
      aria-label={`${label}: ${pick("成交额与价值捕获；悬停或使用左右方向键查看当日数据", "volume and value capture; hover or use the arrow keys to inspect daily data")}`}
      onPointerMove={(event) => { cancelHide(); setActiveIndex(chartPointerIndex(event, width, plotLeft, plotRight, points.length)); }}
      onPointerLeave={deferHide}
      onPointerDown={(event) => {
        const index = chartPointerIndex(event, width, plotLeft, plotRight, points.length);
        setActiveIndex(index);
        if (event.pointerType !== "mouse") selectedIndex.current = index;
      }}
      onFocus={() => setActiveIndex((current) => current ?? Math.max(0, points.length - 1))}
      onBlur={(event) => {
        const nextTarget = event.relatedTarget;
        if (nextTarget instanceof Node && event.currentTarget.parentElement?.contains(nextTarget)) return;
        setActiveIndex(selectedIndex.current);
      }}
      onKeyDown={(event) => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        setActiveIndex((current) => Math.min(points.length - 1, Math.max(0, (current ?? points.length - 1) + (event.key === "ArrowRight" ? 1 : -1))));
      }}
    >
      {[0, .5, 1].map(step => <g key={step}><line x1={plotLeft} x2={plotRight} y1={plotBottom - step * (plotBottom - plotTop)} y2={plotBottom - step * (plotBottom - plotTop)} stroke="#343944" strokeDasharray="3 6" /><text x={plotLeft - 7} y={plotBottom - step * (plotBottom - plotTop) + 4} textAnchor="end" fill="#8f99aa" fontSize="10">{compact(maxVolume * step, locale)}</text><text x={plotRight + 7} y={plotBottom - step * (plotBottom - plotTop) + 4} textAnchor="start" fill="#8f99aa" fontSize="10">{compact(maxBuyback * step, locale)}</text></g>)}
      <path d={linePath(volume, x, yVolume)} fill="none" stroke="#77a8ff" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
      <path d={linePath(buyback, x, yBuyback)} fill="none" stroke={accent} strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
      {activeIndex != null && <line className="chart-active-guide" x1={x(activeIndex)} x2={x(activeIndex)} y1={plotTop} y2={plotBottom} stroke="#aeb9ca" strokeDasharray="3 4" />}
      {points.map((point, index) => <g key={point.day}>{volume[index] != null && <circle cx={x(index)} cy={yVolume(volume[index]!)} r={activeIndex === index ? "4" : "2"} fill="#77a8ff" stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />}{buyback[index] != null && <circle cx={x(index)} cy={yBuyback(buyback[index]!)} r={activeIndex === index ? "4.5" : "2.5"} fill={accent} stroke={activeIndex === index ? "#eef3ff" : "none"} strokeWidth="1.5" />}</g>)}
      {points.flatMap((point, index) => {
        const events = eventsByIndex[index];
        const value = buyback[index];
        if (!events.length || value == null) return [];
        const eventOrdinal = eventsByIndex.slice(0, index).filter((items) => items.length > 0).length;
        const markerOffset = eventOrdinal % 2 === 0 ? -13 : 24;
        const markerY = Math.min(plotBottom - 9, Math.max(plotTop + 9, yBuyback(value) + markerOffset));
        const eventLabel = events.map((event) => locale === "zh" ? event.titleZh : event.titleEn).join("；");
        return [<g
          key={`${protocol}-${point.day}`}
          className="buyback-event-marker"
          role="button"
          tabIndex={0}
          aria-label={pick(`${label} ${point.day}：${eventLabel}`, `${label} ${point.day}: ${eventLabel}`)}
          aria-haspopup="dialog"
          onPointerEnter={() => { cancelHide(); setActiveIndex(index); }}
          onPointerLeave={deferHide}
          onFocus={() => { cancelHide(); setActiveIndex(index); selectedIndex.current = index; }}
          onBlur={deferHide}
          onClick={(event) => { event.stopPropagation(); setActiveIndex(index); selectedIndex.current = index; }}
          onKeyDown={(event) => {
            if (event.key !== "Enter" && event.key !== " ") return;
            event.preventDefault();
            setActiveIndex(index);
            selectedIndex.current = index;
          }}
        >
          <circle cx={x(index)} cy={markerY} r="7" />
          <text x={x(index)} y={markerY + 3.2} textAnchor="middle">i</text>
        </g>];
      })}
      {tickIndexes.map(index => <text key={index} x={x(index)} y={height - 8} textAnchor="middle" fill="#8f99aa" fontSize="10">{points[index]?.day.slice(5)}</text>)}
      {!volume.some(value => value != null) && !buyback.some(value => value != null) && <text x={width / 2} y={height / 2} textAnchor="middle" fill="#8f99aa" fontSize="13">{pick("等待首个 UTC 日快照", "Awaiting the first UTC-day snapshot")}</text>}
    </svg>
    {activeIndex != null && points[activeIndex] && <DailyChartTooltip
      day={points[activeIndex].day}
      index={activeIndex}
      count={points.length}
      rows={[
        { label: pick("24H 成交额", "24H volume"), value: points[activeIndex].volume, unit: "USD", color: "#77a8ff" },
        { label: captureLabel, value: points[activeIndex].capture, unit, color: accent, estimated: points[activeIndex].estimated },
      ]}
      events={eventsByIndex[activeIndex]}
      onPointerEnter={cancelHide}
      onPointerLeave={deferHide}
    />}
    </div>
  </div>;
}
