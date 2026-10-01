"use client";

import { LocalizedLink as Link } from "./LocalizedLink";
import { useCallback, useEffect, useRef, useState } from "react";
import { useLanguage } from "./Language";
import { EmptyState, StatusBadge } from "./UI";
import { cachedApiFetch } from "@/lib/api-cache";
import { useVisiblePolling } from "./useVisiblePolling";

type ListingEvent = {
  id: string;
  market_id: string;
  symbol: string;
  name: string;
  platform: string;
  instrument_type: string;
  event: string;
  first_observed_event?: string;
  detected_at: string;
  tradable_at: string | null;
  tradable_confirmed_at?: string | null;
  latest_event?: string;
  latest_event_at?: string | null;
  event_types?: string[];
  event_count?: number;
  mapping_status: string;
  market_status: string;
  evidence_status: string;
  official_listing_status: string;
  first_seen_at: string;
  last_seen_at: string;
  raw_response_id: string;
  quote_raw_response_id?: string | null;
  na_reason: string;
};

type ListingMeta = {
  as_of: string | null;
  retrieved_at?: string | null;
  monitoring_started_at?: string | null;
  validation_status: string;
  data_mode: string;
  sample_size: number;
  na_reason?: string | null;
  calculation_version?: string;
  event_counts?: Record<string, number>;
  current_market_count?: number;
  historical_market_count?: number;
  current_not_observed_market_count?: number;
  market_status_counts?: Record<string, number>;
  tracked_market_count?: number;
  notice: string;
};

export type ListingPage = {
  data: {
    items: ListingEvent[];
    page: { limit: number; next_cursor: string | null; has_more: boolean };
  };
  meta: ListingMeta;
};

const API_BASE = (process.env.NEXT_PUBLIC_API_BASE_URL ?? "").replace(/\/$/, "");
const PAGE_SIZE = 50;

const eventCopy: Record<string, [string, string]> = {
  BASELINE_OBSERVED: ["监测基线", "Monitoring baseline"],
  FIRST_SEEN_BY_CARRYSCOPE: ["首次发现", "First seen"],
  FIRST_VALID_TRADABLE: ["首次有效报价", "First valid quote"],
  NO_LONGER_OBSERVED: ["不再观察到", "No longer observed"],
  REAPPEARED: ["重新出现", "Reappeared"],
};

function utc(value: string | null | undefined) {
  if (!value) return "N/A";
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return "N/A";
  return `${date.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}

function eventTone(event: string) {
  if (event === "FIRST_SEEN_BY_CARRYSCOPE" || event === "REAPPEARED") return "good" as const;
  if (event === "NO_LONGER_OBSERVED") return "critical" as const;
  if (event === "FIRST_VALID_TRADABLE") return "info" as const;
  return "muted" as const;
}

function EventName({ event }: { event: string }) {
  const { pick } = useLanguage();
  const copy = eventCopy[event];
  return <>{copy ? pick(copy[0], copy[1]) : event}</>;
}

function displayedEvent(item: ListingEvent, filter = "") {
  return filter || item.latest_event || item.event;
}

function firstObservedLabel(item: ListingEvent, pick: (zh: string, en: string) => string) {
  return item.first_observed_event === "BASELINE_OBSERVED"
    ? pick("监测基线首次观测", "First observed at monitoring baseline")
    : pick("首次系统发现", "First detected by system");
}

export function ListingTracker() {
  const { pick } = useLanguage();
  const [rows, setRows] = useState<ListingEvent[]>([]);
  const [meta, setMeta] = useState<ListingMeta | null>(null);
  const [page, setPage] = useState<ListingPage["data"]["page"] | null>(null);
  const [eventFilter, setEventFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [history, setHistory] = useState<(string | null)[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sequence = useRef(0);
  const hasRows = useRef(false);

  const load = useCallback(async (background = false) => {
    const requestId = ++sequence.current;
    const params = new URLSearchParams({ platform: "Variational", limit: String(PAGE_SIZE), view: "markets" });
    if (eventFilter) params.set("event", eventFilter);
    if (search) params.set("search", search);
    if (cursor) params.set("cursor", cursor);
    if (background) setRefreshing(true);
    else setLoading(true);
    try {
      const response = await cachedApiFetch(`${API_BASE}/api/v1/listings?${params}`, {}, { preferCache: !background });
      if (!response.ok) throw new Error(`API_${response.status}`);
      const body = await response.json() as ListingPage;
      if (requestId !== sequence.current) return;
      setRows(body.data.items);
      setPage(body.data.page);
      setMeta(body.meta);
      hasRows.current = body.data.items.length > 0;
      setError(null);
    } catch {
      if (requestId === sequence.current) {
        setError(hasRows.current ? "REFRESH_FAILED_SHOWING_LAST_SUCCESS" : "LIVE_DATA_UNAVAILABLE");
      }
    } finally {
      if (requestId === sequence.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [cursor, eventFilter, search]);

  useEffect(() => {
    const initial = window.setTimeout(() => void load(false), 0);
    const timer = window.setInterval(() => void load(true), 60_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [load]);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setCursor(null);
      setHistory([]);
      setSearch(searchInput.trim());
    }, 350);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const counts = meta?.event_counts ?? {};
  const resetPage = (action: () => void) => {
    setCursor(null);
    setHistory([]);
    action();
  };

  return <>
    <div className="listing-coverage">
      <div><small>{pick("监测范围", "MONITORING SCOPE")}</small><strong>{pick("自本站监测起点向前记录", "Prospective from the perpdex.io monitoring baseline")}</strong></div>
      <div><small>{pick("覆盖起点", "COVERAGE START")}</small><strong className="mono">{utc(meta?.monitoring_started_at)}</strong></div>
      <div><small>{pick("口径说明", "INTERPRETATION")}</small><strong>{pick("当前在架按最新状态；历史事件永久保留", "Current markets use latest status; historical events remain")}</strong></div>
    </div>

    <div className="listing-stats listing-stats-live">
      <div><span>{pick("当前在架市场", "CURRENT LISTED MARKETS")}</span><strong>{meta?.current_market_count ?? meta?.tracked_market_count ?? "—"}</strong></div>
      <div><span>{pick("历史发现总数", "HISTORICAL DISCOVERED")}</span><strong>{meta?.historical_market_count ?? meta?.tracked_market_count ?? "—"}</strong></div>
      <div><span>{pick("监测起点后新增", "NEW SINCE BASELINE")}</span><strong>{counts.FIRST_SEEN_BY_CARRYSCOPE ?? 0}</strong></div>
      <div><span>{pick("当前未观察到", "CURRENTLY NOT OBSERVED")}</span><strong>{meta?.current_not_observed_market_count ?? counts.NO_LONGER_OBSERVED ?? 0}</strong></div>
    </div>

    <div className="listing-toolbar">
      <label>{pick("搜索标的", "Search market")}<input value={searchInput} onChange={(event) => setSearchInput(event.target.value)} placeholder={pick("Ticker 或名称", "Ticker or name")} /></label>
      <label>{pick("事件类型", "Event type")}<select value={eventFilter} onChange={(event) => resetPage(() => setEventFilter(event.target.value))}>
        <option value="">{pick("全部事件", "All events")}</option>
        {Object.entries(eventCopy).map(([value, copy]) => <option key={value} value={value}>{pick(copy[0], copy[1])}</option>)}
      </select></label>
      <span className="listing-refresh">{refreshing ? pick("正在刷新…", "Refreshing…") : `AS OF ${utc(meta?.as_of)}`}</span>
    </div>

    {error && <div className="market-alert critical"><strong>{error}</strong><span>{pick("保留最后一次成功结果；不会把错误显示为零。", "The last successful result is retained; errors are never rendered as zero.")}</span></div>}
    {loading && rows.length === 0 ? <div className="market-loading">{pick("正在读取上市事件账本…", "Loading listing event ledger…")}</div> : rows.length === 0 ? <EmptyState title={pick("当前筛选没有事件", "No events for this filter")} reason={pick("基线不是历史上市记录；只有监测开始后的可验证变化才会新增。", "The baseline is not listing history; only verifiable changes after monitoring began are added.")} /> : <div className="timeline listing-timeline">{rows.map((item, index) => <article key={item.id}>
      <span className="timeline-index">{String(history.length * PAGE_SIZE + index + 1).padStart(2, "0")}</span>
      <div>
        <h3>{item.symbol} <StatusBadge tone={eventTone(displayedEvent(item, eventFilter))}><EventName event={displayedEvent(item, eventFilter)} /></StatusBadge></h3>
        <p>{item.name} · {item.platform} · {item.instrument_type}</p>
        <p>{firstObservedLabel(item, pick)} <span className="mono">{utc(item.detected_at)}</span></p>
        <p>{pick("首次有效报价（上游时间）", "First valid quote (provider time)")} <span className="mono">{utc(item.tradable_at)}</span></p>
        {item.tradable_confirmed_at && <p>{pick("本站报价确认", "Quote confirmed by perpdex.io")} <span className="mono">{utc(item.tradable_confirmed_at)}</span></p>}
        <small>{pick("映射", "Mapping")} · {item.mapping_status} · EVIDENCE {item.evidence_status} · {pick("里程碑", "MILESTONES")} {item.event_count ?? 1}</small>
      </div>
      <div className="listing-event-state"><StatusBadge tone={item.market_status === "OBSERVED" ? "good" : item.market_status === "NO_LONGER_OBSERVED" ? "critical" : "warning"}>{item.market_status}</StatusBadge><small>{pick("官方上市时间", "Official listing time")} · {item.official_listing_status}</small></div>
    </article>)}</div>}

    <div className="pagination-bar">
      <button type="button" disabled={history.length === 0} onClick={() => {
        const next = [...history];
        setCursor(next.pop() ?? null);
        setHistory(next);
      }}>{pick("上一页", "Previous")}</button>
      <span>{pick("每页最多 50 条 · 60 秒刷新", "Up to 50 rows per page · refreshes every 60 seconds")}</span>
      <button type="button" disabled={!page?.has_more || !page.next_cursor} onClick={() => {
        setHistory((value) => [...value, cursor]);
        setCursor(page?.next_cursor ?? null);
      }}>{pick("下一页", "Next")}</button>
    </div>
    <p className="listing-disclaimer">{pick("默认按资产合并里程碑，同一标的只显示一行；首次系统发现、上游首次有效报价与本站确认时间分别记录。当前在架市场会剔除最新完整市场集合中已不再观察到的标的；底层事件证据仍永久保留。首次发现时间不等同于官方上市时间。", "Milestones are consolidated by market by default, so each instrument appears once. System discovery, the provider quote timestamp and perpdex.io confirmation time remain separate. Current listed markets exclude instruments no longer present in the latest complete market set, while the underlying event evidence remains append-only. First-seen time is not an official listing timestamp.")}</p>
  </>;
}

export function RecentListingEvents({ initialPage = null }: { initialPage?: ListingPage | null } = {}) {
  const { pick } = useLanguage();
  const [rows, setRows] = useState<ListingEvent[]>(initialPage?.data.items ?? []);
  const [hasLoaded, setHasLoaded] = useState(initialPage !== null);
  const [failed, setFailed] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    const controller = new AbortController();
    setRefreshing(true);
    try {
      const response = await cachedApiFetch(
        `${API_BASE}/api/v1/listings?platform=Variational&view=markets&limit=5`,
        { signal: controller.signal },
        // This compact view must use the same fresh ledger window as the full
        // tracker. Cache Storage remains a failure fallback inside the helper.
        { preferCache: false },
      );
      if (!response.ok) throw new Error(`API_${response.status}`);
      const body = await response.json() as ListingPage;
      setRows(body.data.items);
      setHasLoaded(true);
      setFailed(false);
    } catch (error: unknown) {
      if (!(error instanceof DOMException && error.name === "AbortError")) setFailed(true);
    } finally {
      setRefreshing(false);
    }
  }, []);
  useVisiblePolling(load, initialPage !== null);

  if (failed && rows.length === 0) return <div className="event-list-empty">{pick("上市事件暂不可用", "Listing events unavailable")}</div>;
  if (rows.length === 0) return <div className="event-list-empty">{hasLoaded
    ? pick("暂无近期上市事件", "No recent listing events")
    : pick("正在读取真实事件账本…", "Loading the live event ledger…")}</div>;
  return <>
    {failed && <div className="market-alert critical"><strong>REFRESH_FAILED</strong><span>{pick("保留最后一次成功的上市事件。", "Showing the last successful listing events.")}</span></div>}
    <div className="event-list">{rows.map((item) => <div key={item.id}>
      <span className={`event-dot ${displayedEvent(item).toLowerCase()}`} />
      <strong>{item.symbol}</strong>
      <span><EventName event={item.latest_event ?? item.event} /></span>
      <small>
        {firstObservedLabel(item, pick)} {utc(item.detected_at)}
        {item.tradable_at ? ` · ${pick("首次有效报价（上游时间）", "First valid quote (provider time)")} ${utc(item.tradable_at)}` : ""}
      </small>
      <StatusBadge tone={eventTone(item.latest_event ?? item.event)}>{item.market_status}</StatusBadge>
    </div>)}</div>
    <Link className="listing-home-link" href="/dex/variational/listings">{refreshing ? pick("正在同步事件…", "Syncing events…") : pick("查看完整上市追踪", "Open full listings tracker")} →</Link>
  </>;
}
