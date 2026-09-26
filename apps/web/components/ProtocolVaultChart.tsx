"use client";

import * as echarts from "echarts";
import { useEffect, useRef } from "react";
import { useLanguage } from "./Language";

export type ProtocolVaultPoint = {
  snapshot_date_utc: string;
  retrieved_at: string;
  balance_usdc: string;
  change_usdc: string | null;
  source_block_number: number;
};

export function ProtocolVaultChart({ points }: { points: ProtocolVaultPoint[] }) {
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
          const change = point.change_usdc === null ? "N/A" : `${Number(point.change_usdc) >= 0 ? "+" : ""}${Number(point.change_usdc).toLocaleString("en-US", { maximumFractionDigits: 2 })} USDC`;
          return `${point.snapshot_date_utc.slice(0, 10)}<br/>${pick("余额", "Balance")} ${balance} USDC<br/>${pick("较前次", "Change")} ${change}<br/>${pick("抓取", "Retrieved")} ${point.retrieved_at.replace("T", " ").replace("+00:00", " UTC")}<br/>${pick("区块", "Block")} ${point.source_block_number}`;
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
        scale: true,
        axisLabel: { color: "#7790a4", formatter: (value: number) => `${(value / 1_000_000).toFixed(1)}M` },
        splitLine: { lineStyle: { color: "#303540" } },
      },
      series: [{
        name: pick("USDC 余额", "USDC Balance"),
        type: "bar",
        data: points.map((point) => Number(point.balance_usdc)),
        barMaxWidth: 36,
        itemStyle: { color: "#9472c5", borderRadius: [4, 4, 0, 0] },
      }],
    });
    const resize = () => chart.resize();
    window.addEventListener("resize", resize);
    return () => { window.removeEventListener("resize", resize); chart.dispose(); };
  }, [pick, points]);

  return <div className="protocol-vault-chart" ref={ref} aria-label={pick("协议金库 Arbitrum 原生 USDC 每日余额柱状图", "Daily Arbitrum native-USDC balance chart for the protocol treasury")} />;
}
