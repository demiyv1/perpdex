"use client";

import { useEffect, useState } from "react";
import { Panel, StatusBadge } from "./UI";
import { bi } from "@/lib/i18n";
import { useLanguage } from "./Language";
import { cachedApiFetch } from "@/lib/api-cache";

type ScheduleHealth = {
  classified_swaps: number;
  mapped_swaps: number;
  unmapped_swaps: number;
  coverage_ratio: string | null;
  mapping_version: string;
  status: string;
  unmapped_tickers: string[];
  last_document_sync: string | null;
  document_freshness: string;
  parser_status: string;
  auto_verified_count: number;
  unresolved_tickers: string[];
  active_version: string;
};

type ObservationPipeline = {
  status: string;
  last_success_at: string | null;
  last_failure_at: string | null;
  age_seconds: string | null;
  stale_after_seconds: number;
  schema_parser_status: string;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");

export function SwapScheduleHealth() {
  const { pick } = useLanguage();
  const [health, setHealth] = useState<ScheduleHealth | null>(null);
  const [observation, setObservation] = useState<ObservationPipeline | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    const load = (preferCache = true) => {
      void cachedApiFetch(`${API_BASE}/api/v1/data-health`, {
        signal: controller.signal,
      }, { preferCache })
        .then(response => {
          if (!response.ok) throw new Error(String(response.status));
          return response.json();
        })
        .then(body => {
          setHealth(body.data.swap_schedule as ScheduleHealth);
          setObservation((body.data.observation_pipeline ?? null) as ObservationPipeline | null);
          setError(false);
        })
        .catch(reason => {
          if (reason instanceof DOMException && reason.name === "AbortError") return;
          setError(true);
        });
    };
    load(true);
    const timer = window.setInterval(() => load(false), 60_000);
    return () => {
      window.clearInterval(timer);
      controller.abort();
    };
  }, []);

  return <Panel title={bi("Swap 交易时段", "Swap Trading Schedule")} sub={bi("标准时段映射覆盖；状态不是 API 直接返回", "Standard-hours mapping coverage; status is computed, not returned directly by the API")}>
    <div className="schedule-health">
      <div><small>MAPPED / CLASSIFIED</small><strong>{health ? `${health.mapped_swaps} / ${health.classified_swaps}` : "—"}</strong></div>
      <div><small>COVERAGE</small><strong>{health?.coverage_ratio === null || !health ? "N/A" : `${(Number(health.coverage_ratio) * 100).toFixed(1)}%`}</strong></div>
      <div><small>STATUS</small><StatusBadge tone={health?.status === "PASS" ? "good" : "warning"}>{error ? "UNAVAILABLE" : health?.status ?? "LOADING"}</StatusBadge></div>
      <div><small>DOCUMENT</small><strong>{health?.document_freshness ?? "—"}</strong></div>
      <div><small>AUTO VERIFIED</small><strong>{health?.auto_verified_count ?? "—"}</strong></div>
      <div><small>PARSER</small><StatusBadge tone={health?.parser_status === "PASS" ? "good" : "warning"}>{health?.parser_status ?? "LOADING"}</StatusBadge></div>
    </div>
    <div className={`schedule-warning ${health?.unmapped_swaps ? "visible" : ""}`}>
      <strong>{health?.unmapped_swaps ? "UNMAPPED_SWAP_SCHEDULE" : "NO_UNMAPPED_SWAP"}</strong>
      <p>{health?.unmapped_swaps ? pick(`尚未映射：${health.unmapped_tickers.join(", ")}；这些合约保持 UNKNOWN。`, `Unmapped: ${health.unmapped_tickers.join(", ")}. These contracts remain UNKNOWN.`) : pick("当前严格识别的 Swap 均已有精确标准时段。", "Every strictly classified Swap currently has an exact standard-hours mapping.")}</p>
      <small>{health?.mapping_version ?? pick("等待 API", "Waiting for API")} · LAST SYNC {health?.last_document_sync ?? "N/A"}</small>
    </div>
    <div className={`schedule-warning ${observation?.status !== "PASS" ? "visible" : ""}`}>
      <strong>OBSERVATION PIPELINE · {observation?.status ?? "LOADING"}</strong>
      <p>{pick("小时历史观察与实时开仓门禁已分离；超过两小时没有成功记录将触发告警。", "Hourly historical observations are separated from live entry gates. No successful record for more than two hours triggers an alert.")}</p>
      <small>LAST SUCCESS {observation?.last_success_at ?? "N/A"} · LAST FAILURE {observation?.last_failure_at ?? "N/A"} · AGE {observation?.age_seconds == null ? "N/A" : `${Math.round(Number(observation.age_seconds))}s`}</small>
    </div>
  </Panel>;
}
