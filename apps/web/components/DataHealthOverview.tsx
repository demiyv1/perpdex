"use client";

import { useEffect, useState } from "react";
import { MetricCard, Panel, StatusBadge } from "./UI";
import { bi } from "@/lib/i18n";
import { useLanguage } from "./Language";
import { cachedApiFetch } from "@/lib/api-cache";

type HealthPayload = {
  overall: string;
  last_ingest?: string | null;
  open_alerts: string[];
  observation_pipeline?: {
    status: string;
    last_success_at: string | null;
    last_failure_at: string | null;
    age_seconds: string | null;
    schema_parser_status: string;
  };
  long_hold_experiment?: {
    overall: string;
    candidate_count?: number;
    ready_count?: number;
    blocked_reasons?: string[];
  };
  olp_monitor?: {
    overall: string;
    publication_gate: string;
    pool_count?: number;
    unresolved_anomalies?: number;
    latest_snapshot?: { captured_at: string; block_number: number; expected_count: number; observed_count: number; status: string; failure_reason: string | null } | null;
    checkpoints?: Array<{ stream: string; next_block: number; last_confirmed_block: number | null; status: string }>;
    backfill_progress?: {
      start_block: number;
      target_block: number;
      progress_percent: string;
      stream_count: number;
      streams: Array<{
        stream: string;
        status: string;
        progress_percent: string;
        completed_blocks: number;
        total_blocks: number;
        last_confirmed_block: number | null;
      }>;
    } | null;
  };
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");
const displayTime = (value?: string | null) => value ? new Date(value).toISOString().slice(0, 19).replace("T", " ") + " UTC" : "N/A";
const progressValue = (value?: string | null) => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.max(0, Math.min(100, parsed)) : null;
};

const streamLabel = (stream: string, language: "zh" | "en") => {
  const labels: Record<string, { zh: string; en: string }> = {
    pool_created: { zh: "Pool 注册", en: "Pool registry" },
    protocol_events: { zh: "协议事件", en: "Protocol events" },
    pool_returns: { zh: "Pool 回流", en: "Pool returns" },
    receipt_flows: { zh: "交易回执", en: "Receipt flows" },
    user_deposits: { zh: "已核验用户普通入金", en: "Verified ordinary user deposits" },
  };
  return labels[stream]?.[language] ?? stream;
};

export function DataHealthOverview() {
  const { locale, pick } = useLanguage();
  const [health, setHealth] = useState<HealthPayload | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let active = true;
    async function load(preferCache = true) {
      try {
        const response = await cachedApiFetch(`${API_BASE}/api/v1/data-health`, {}, { preferCache });
        if (!response.ok) throw new Error(String(response.status));
        const body = await response.json();
        if (active) { setHealth(body.data as HealthPayload); setError(false); }
      } catch {
        if (active) setError(true);
      }
    }
    void load(true);
    const timer = window.setInterval(() => void load(false), 60_000);
    return () => { active = false; window.clearInterval(timer); };
  }, []);

  const observation = health?.observation_pipeline;
  const experiment = health?.long_hold_experiment;
  const olp = health?.olp_monitor;
  const olpProgress = progressValue(olp?.backfill_progress?.progress_percent);
  const alerts = health?.open_alerts ?? [];
  const observationAge = observation?.age_seconds == null ? "AGE N/A" : `AGE ${Math.round(Number(observation.age_seconds))}S`;
  return <>
    <div className="metric-grid">
      <MetricCard source={bi("系统状态", "System status")} label={bi("全站数据状态", "Site data status")} definition={bi("综合各采集任务、数据年龄和发布门禁的系统状态；不代表协议或资产安全评级。", "Combined status of collection jobs, data age and publication gates; not a protocol or asset safety rating.")} value={error ? "UNAVAILABLE" : health?.overall ?? "LOADING"} detail={`${pick("最后采集", "Last ingest")} ${displayTime(health?.last_ingest)}`} tone={error ? "critical" : "info"} meta={`LIVE · API · ${error ? "REFRESH_FAILED" : health?.overall ?? "LOADING"}`} />
      <MetricCard source={bi("系统状态", "System status")} label={bi("市场历史快照", "Market history snapshots")} value={observation?.status ?? "LOADING"} detail={`${pick("最后成功", "Last success")} ${displayTime(observation?.last_success_at)}`} tone={observation?.status === "PASS" ? "good" : "warning"} meta={`LIVE · ${observationAge} · SCHEMA ${observation?.schema_parser_status ?? "N/A"}`} />
      <MetricCard source={bi("系统状态", "System status")} label={bi("长期成本实验数据", "Long-hold study data")} definition={bi("显示长期成本实验的候选资产与完成全部开仓门禁的资产数量，不代表实验已经形成长期结论。", "Shows study candidates and assets that passed all entry gates; it does not mean the study has enough evidence for a long-run conclusion.")} value={experiment?.overall ?? "LOADING"} detail={`${experiment?.ready_count ?? 0} / ${experiment?.candidate_count ?? 0} ${pick("满足启动条件", "entry-ready")}`} tone={experiment?.overall === "PASS" ? "good" : "warning"} meta={`LIVE · V3 · n=${experiment?.candidate_count ?? 0}`} />
      <MetricCard source={bi("系统状态", "System status")} label={bi("待处理数据告警", "Data alerts requiring review")} definition={bi("采集缺口、结构变化或对账异常等数据工程告警；不自动等同于协议发生安全事故。", "Data-engineering alerts such as collection gaps, schema changes or reconciliation anomalies; not automatically a protocol security incident.")} value={String(alerts.length)} detail={bi("已去重的当前数据告警", "Current deduplicated data alerts")} tone={alerts.length ? "critical" : "good"} meta={`LIVE · DEDUP · n=${alerts.length}`} />
      <MetricCard source={bi("链上核验", "On-chain")} label={bi("OLP 链上历史回填", "OLP on-chain backfill")} definition={bi("表示需要扫描的历史区块范围完成了多少；100% 只表示索引覆盖完成，不代表没有业务风险。", "Share of the required historical block range indexed. 100% means indexing coverage is complete, not that the protocol is risk-free.")} value={olpProgress == null ? "LOADING" : `${olpProgress.toFixed(2)}%`} detail={`${olp?.pool_count ?? 0} Pools · ${olp?.unresolved_anomalies ?? 0} ${pick("待处理数据异常", "unresolved data anomalies")}`} tone={olp?.overall === "PASS" ? "good" : "warning"} meta={`ARBITRUM · ${olp?.publication_gate ?? "BACKFILLING"}`} />
    </div>
    <div className="dashboard-grid">
      <Panel title={bi("数据链路健康", "Pipeline Health")} sub={bi("数据年龄、失败时间和业务门禁分开记录", "Data age, failure time and business gates are recorded separately")} className="span-2">
        <div className="health-list">
          <div><strong>{pick("历史观察", "Observation history")}</strong><StatusBadge tone={observation?.status === "PASS" ? "good" : "warning"}>{observation?.status ?? "LOADING"}</StatusBadge><span>schema {observation?.schema_parser_status ?? "N/A"} · age {observation?.age_seconds == null ? "N/A" : `${Math.round(Number(observation.age_seconds))}s`}</span><small>{displayTime(observation?.last_failure_at)}</small></div>
          <div><strong>{pick("长期对照入场", "Long-hold entry")}</strong><StatusBadge tone={experiment?.overall === "PASS" ? "good" : "warning"}>{experiment?.overall ?? "LOADING"}</StatusBadge><span>{experiment?.blocked_reasons?.join(", ") || "NO_BLOCKING_REASON"}</span><small>{experiment?.ready_count ?? 0} {pick("就绪", "ready")}</small></div>
          <div><strong>{pick("OLP 链上核验", "OLP on-chain verification")}</strong><StatusBadge tone={olp?.overall === "PASS" ? "good" : "warning"}>{olp?.publication_gate ?? "BACKFILLING"}</StatusBadge><span>{olp?.latest_snapshot ? `${olp.latest_snapshot.observed_count}/${olp.latest_snapshot.expected_count} pools · block ${olp.latest_snapshot.block_number}` : "NO_COMPLETE_SNAPSHOT"}</span><small>{olp?.checkpoints?.map(item => `${item.stream}:${item.status}`).join(" · ") || "NO_CHECKPOINT"}</small></div>
          <div className="olp-backfill-row"><strong>{pick("历史回填进度", "Historical backfill")}</strong><StatusBadge tone={olpProgress === 100 ? "good" : "info"}>{olpProgress == null ? "N/A" : `${olpProgress.toFixed(2)}%`}</StatusBadge><span className="olp-backfill-detail"><i aria-hidden="true"><b style={{ width: `${olpProgress ?? 0}%` }} /></i><em>{olp?.backfill_progress?.streams.map(item => `${streamLabel(item.stream, locale)} ${Number(item.progress_percent).toFixed(2)}%`).join(" · ") || pick("等待 checkpoint", "Waiting for checkpoints")}</em></span><small>{olp?.backfill_progress ? `${olp.backfill_progress.start_block.toLocaleString()} → ${olp.backfill_progress.target_block.toLocaleString()}` : "N/A"}</small></div>
        </div>
      </Panel>
      <Panel title={bi("未关闭告警", "Open Alerts")} sub={bi("缺失数据不会显示为零", "Missing data is never rendered as zero")}>
        <div className="alert-list">{alerts.length ? alerts.map(alert => <article className="alert warning" key={alert}><strong>{alert}</strong></article>) : <article className="alert"><strong>NO_OPEN_ALERTS</strong></article>}</div>
      </Panel>
    </div>
  </>;
}
