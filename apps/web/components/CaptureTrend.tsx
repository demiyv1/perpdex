"use client";

import { useEffect, useId, useRef, useState } from "react";
import type { CapturePoint } from "@/lib/dex";
import { useLanguage } from "./Language";

export function CaptureTrend({ points, field, label, unit, selectedDay, accent = "#c9f66b", dark = false, height = 260 }: {
  points: CapturePoint[]; field: "capture" | "balance" | "per_billion";
  label: string; unit: string; selectedDay?: string; accent?: string; dark?: boolean; height?: number;
}) {
  const { pick } = useLanguage();
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(800);
  const gradient = useId().replace(/:/g, "");
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const values = points.map(point => point[field] != null && Number.isFinite(Number(point[field])) ? Number(point[field]) : null);
  const valid = values.filter((value): value is number => value != null);
  const low = Math.min(0, ...valid), high = Math.max(1, ...valid);
  const x = (index: number) => 55 + index * ((width - 72) / 29);
  const y = (value: number) => height - 42 - (value - low) / (high - low) * (height - 70);
  const segments: { x: number; y: number }[][] = [];
  values.forEach((value, index) => {
    if (value == null) return;
    if (index === 0 || values[index - 1] == null) segments.push([]);
    segments.at(-1)!.push({ x: x(index), y: y(value) });
  });
  const path = segments.map(segment => segment.map((point, index) => `${index ? "L" : "M"}${point.x},${point.y}`).join(" ")).join(" ");
  const area = segments.filter(segment => segment.length > 1).map(segment => `M${segment[0].x},${y(0)} ${segment.map(point => `L${point.x},${point.y}`).join(" ")} L${segment.at(-1)!.x},${y(0)} Z`).join(" ");
  const textColor = dark ? "#929aaa" : "#778178";
  return <div ref={ref} className="capture-trend"><svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`${label}, ${points[0]?.day ?? ""} – ${points.at(-1)?.day ?? ""}`}>
    <defs><linearGradient id={gradient} x1="0" x2="0" y1="0" y2="1"><stop offset="0%" stopColor={accent} stopOpacity={dark ? ".2" : ".1"} /><stop offset="100%" stopColor={accent} stopOpacity="0" /></linearGradient></defs>
    {[0, .5, 1].map(t => { const value = low + (high - low) * t; return <g key={t}><line x1="55" x2={width - 17} y1={y(value)} y2={y(value)} stroke={dark ? "#343944" : "#dfe4dc"} strokeDasharray="3 6" /><text x="45" y={y(value) + 4} textAnchor="end" fill={textColor} fontSize="11">{Intl.NumberFormat(undefined, { notation: "compact" }).format(value)}</text></g>; })}
    <path d={area} fill={`url(#${gradient})`} />
    <path d={path} fill="none" stroke={accent} strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
    {points.map((point, index) => values[index] == null ? null : <g key={point.day}>{point.day === selectedDay && <line x1={x(index)} x2={x(index)} y1="20" y2={height - 42} stroke={textColor} strokeDasharray="2 5" opacity=".45" />}<circle cx={x(index)} cy={y(values[index]!)} r={point.day === selectedDay ? 4.5 : 2} fill={point.coverage === "PARTIAL" ? "#e7b668" : accent}><title>{point.day}: {values[index]!.toLocaleString(undefined, { maximumFractionDigits: 2 })} {unit} · {point.coverage}</title></circle></g>)}
    {[0, 7, 14, 21, 29].map(index => <text key={index} x={x(index)} y={height - 11} textAnchor="middle" fill={textColor} fontSize="11">{points[index]?.day.slice(5)}</text>)}
    {!valid.length && <text x={width / 2} y={height / 2} textAnchor="middle" fill={textColor} fontSize={width < 450 ? "11" : "14"}>{pick("暂无可核验的同口径数据", "No comparable, verified data yet")}</text>}
  </svg></div>;
}
