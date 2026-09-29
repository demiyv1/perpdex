"use client";

import { echarts } from "@/lib/echarts";
import { useEffect, useRef } from "react";
import { useLanguage } from "./Language";

export type PlatformMetricPoint = {
  snapshot_date_utc: string;
  retrieved_at: string;
  user_open_interest_usd: string;
  total_volume_24h_usd: string;
  market_count: number;
};

function MetricLine({
  points,
  field,
  color,
  label,
  marketLabel,
}: {
  points: PlatformMetricPoint[];
  field: "user_open_interest_usd" | "total_volume_24h_usd";
  color: string;
  label: string;
  marketLabel: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    chart.setOption({
      animationDuration: 450,
      backgroundColor: "transparent",
      grid: { left: 12, right: 18, top: 26, bottom: 26, containLabel: true },
      tooltip: {
        trigger: "axis",
        backgroundColor: "#1a1e26",
        borderColor: "#343b49",
        textStyle: { color: "#eceef4" },
        formatter: (items: Array<{ dataIndex: number }>) => {
          const point = points[items[0]?.dataIndex ?? 0];
          if (!point) return "";
          const value = Number(point[field]).toLocaleString("en-US", {
            style: "currency",
            currency: "USD",
            maximumFractionDigits: 0,
          });
          return `${point.snapshot_date_utc.slice(0, 10)}<br/>${label} ${value}<br/>${marketLabel} ${point.market_count}<br/>${point.retrieved_at.replace("T", " ").replace("+00:00", " UTC")}`;
        },
      },
      xAxis: {
        type: "category",
        boundaryGap: false,
        data: points.map((point) => point.snapshot_date_utc.slice(5, 10)),
        axisLine: { lineStyle: { color: "#343b49" } },
        axisLabel: { color: "#7790a4" },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: "#7790a4", formatter: (value: number) => `$${(value / 1_000_000).toFixed(0)}M` },
        splitLine: { lineStyle: { color: "#303540" } },
      },
      series: [{
        name: label,
        type: "line",
        data: points.map((point) => Number(point[field])),
        showSymbol: points.length < 12,
        symbolSize: 7,
        smooth: 0.2,
        connectNulls: false,
        lineStyle: { width: 2.5, color },
        itemStyle: { color },
        areaStyle: { color: `${color}22` },
      }],
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [color, field, label, marketLabel, points]);
  return <div className="platform-history-chart" ref={ref} aria-label={label} />;
}

export function PlatformMetricCharts({ points }: { points: PlatformMetricPoint[] }) {
  const { pick } = useLanguage();
  return <div className="platform-history-grid">
    <article><header><span>USER OI</span><strong>{pick("用户 OI 日曲线", "Daily User OI")}</strong></header><MetricLine points={points} field="user_open_interest_usd" color="#9472c5" label={pick("用户 OI", "User OI")} marketLabel={pick("市场数", "Markets")} /></article>
    <article><header><span>24H VOLUME</span><strong>{pick("每日 24H 成交额", "Daily 24H Volume")}</strong></header><MetricLine points={points} field="total_volume_24h_usd" color="#68a58c" label={pick("24H 成交额", "24H Volume")} marketLabel={pick("市场数", "Markets")} /></article>
  </div>;
}
