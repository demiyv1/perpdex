"use client";

import { echarts } from "@/lib/echarts";
import { useEffect, useRef } from "react";

export function TrendChart({ values }: { values: number[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    chart.setOption({
      animationDuration: 500,
      backgroundColor: "transparent",
      grid: { left: 12, right: 18, top: 30, bottom: 26, containLabel: true },
      tooltip: { trigger: "axis", backgroundColor: "#1a1e26", borderColor: "#343b49", textStyle: { color: "#eceef4" } },
      xAxis: { type: "category", data: ["09/06", "09/07", "09/08", "09/09", "09/10", "09/11", "09/12"], axisLine: { lineStyle: { color: "#343b49" } }, axisLabel: { color: "#7790a4" } },
      yAxis: { type: "value", min: 88, max: 100, axisLabel: { color: "#7790a4", formatter: "{value}%" }, splitLine: { lineStyle: { color: "#303540" } } },
      series: [{ type: "line", data: values, smooth: 0.35, symbol: "circle", symbolSize: 7, lineStyle: { width: 3, color: "#9472c5" }, itemStyle: { color: "#9472c5" }, areaStyle: { color: { type: "linear", x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: "rgba(148,114,197,.24)" }, { offset: 1, color: "rgba(148,114,197,0)" }] } } }],
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [values]);
  return <div className="trend-chart" ref={ref} aria-label="自然净额演示趋势图" />;
}
