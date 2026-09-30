"use client";

import { echarts } from "@/lib/echarts";
import { useEffect, useRef } from "react";
import { useLanguage } from "./Language";

export type ProtocolVaultPoint = {
  snapshot_date_utc: string;
  retrieved_at: string;
  balance_usdc: string;
  change_usdc: string | null;
  positive_change_usdc: string | null;
  positive_change_calculation_version: string;
  source_block_number: number;
};

export function ProtocolTreasuryIncomeChart({ points }: { points: ProtocolVaultPoint[] }) {
  const { pick } = useLanguage();
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "svg" });
    chart.setOption({
      animationDuration: 450,
      backgroundColor: "transparent",
      grid: { left: 14, right: 20, top: 26, bottom: 26, containLabel: true },
      tooltip: {
        trigger: "axis",
        backgroundColor: "#1a1e26",
        borderColor: "#343b49",
        textStyle: { color: "#eceef4" },
        formatter: (items: Array<{ dataIndex: number }>) => {
          const point = points[items[0]?.dataIndex ?? 0];
          if (!point) return "";
          const balance = Number(point.balance_usdc).toLocaleString("en-US", { maximumFractionDigits: 2 });
          const income = point.positive_change_usdc === null ? "N/A" : `${Number(point.positive_change_usdc).toLocaleString("en-US", { maximumFractionDigits: 2 })} USDC`;
          return `${point.snapshot_date_utc.slice(0, 10)}<br/>${pick("金库正向余额增量（实验）", "Positive treasury balance change (experimental)")} ${income}<br/>${pick("期末余额", "Closing balance")} ${balance} USDC<br/>${pick("抓取", "Retrieved")} ${point.retrieved_at.replace("T", " ").replace("+00:00", " UTC")}<br/>${pick("区块", "Block")} ${point.source_block_number}`;
        },
      },
      xAxis: {
        type: "category",
        data: points.map((point) => point.snapshot_date_utc.slice(5, 10)),
        axisLine: { lineStyle: { color: "#343b49" } },
        axisLabel: { color: "#7790a4" },
      },
      yAxis: {
        type: "value",
        min: 0,
        axisLabel: { color: "#7790a4", formatter: (value: number) => `${(value / 1_000_000).toFixed(1)}M` },
        splitLine: { lineStyle: { color: "#303540" } },
      },
      series: [{
        name: pick("金库正向余额增量（实验）", "Positive treasury balance change (experimental)"),
        type: "bar",
        data: points.map((point) => point.positive_change_usdc === null ? null : Number(point.positive_change_usdc)),
        barMaxWidth: 36,
        itemStyle: { color: "#9472c5", borderRadius: [4, 4, 0, 0] },
      }],
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [pick, points]);

  return <div className="protocol-vault-chart" ref={ref} aria-label={pick("协议金库每日正向余额增量柱状图（实验参考）", "Daily positive treasury balance-change chart (experimental reference)")} />;
}
