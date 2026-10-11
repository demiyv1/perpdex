import type {
  DataHealthPayload,
  ExperimentPayload,
  MarketPayload,
  OlpOverviewPayload,
  PlatformHistoryPayload,
  PlatformStatsPayload,
  ProtocolVaultPayload,
  ResearchSnapshot,
} from "@/components/ResearchOverview";
import type { ListingPage } from "@/components/ListingTracker";
import type { MarketApiPage, MarketView } from "@/components/MarketExplorer";
import type { SwapCostPayload } from "@/components/SwapCostSimulator";
import type { LongHoldDetailPayload, LongHoldExperimentRecord, LongHoldPayload } from "@/components/LongHoldExperiment";
import type { CursorPage, OlpMetricPoint, OlpOverview, OlpOverviewInitialData, OlpView, Pool, Risk, RiskMarket } from "@/components/OlpMonitor";
import type { ProtocolOverviewInitialData } from "@/components/ProtocolOverviewContent";
import type { CaptureData, CapturePayload } from "@/components/useCaptureData";
import { serverApiGet, type ServerApiResult } from "./server-api";

function settled<T>(result: PromiseSettledResult<ServerApiResult<T>>): ServerApiResult<T> {
  return result.status === "fulfilled"
    ? result.value
    : { payload: null, etag: null, error: "API_UNAVAILABLE", freshness: "UNAVAILABLE", lastUpdatedAt: null };
}

export async function prefetchProtocolOverview(includeCapture = true): Promise<ProtocolOverviewInitialData> {
  const results = await Promise.allSettled([
    serverApiGet<MarketPayload>("/api/v1/markets?platform=Variational&instrument_type=SWAP&limit=100"),
    serverApiGet<ExperimentPayload>("/api/v1/experiments/long-hold?limit=50"),
    serverApiGet<ListingPage>("/api/v1/listings?platform=Variational&view=markets&limit=5"),
    serverApiGet<PlatformStatsPayload>("/api/v1/platform-stats"),
    serverApiGet<DataHealthPayload>("/api/v1/data-health"),
    serverApiGet<ProtocolVaultPayload>("/api/v1/protocol-vault?days=30"),
    serverApiGet<PlatformHistoryPayload>("/api/v1/platform-stats/history?days=30"),
    serverApiGet<OlpOverviewPayload>("/api/v1/olp/overview"),
    includeCapture
      ? serverApiGet<CapturePayload>("/api/v1/value-capture")
      : Promise.resolve({ payload: null, etag: null, error: null, freshness: "UNAVAILABLE" as const, lastUpdatedAt: null }),
  ] as const);
  const markets = settled(results[0]);
  const experiments = settled(results[1]);
  const listings = settled(results[2]);
  const platform = settled(results[3]);
  const health = settled(results[4]);
  const protocolVault = settled(results[5]);
  const platformHistory = settled(results[6]);
  const olpOverview = settled(results[7]);
  const capture = settled(results[8]);
  const researchParts = [markets, experiments, listings, platform, health, protocolVault, platformHistory, olpOverview];
  const researchError = researchParts.find(item => item.error)?.error ?? null;
  // Keep independently successful database snapshots. One slow endpoint must
  // never discard the other Last Known Good blocks or force a page-level loader.
  const research: ResearchSnapshot = {
    markets: markets.payload?.data.items ?? null,
    experiments: experiments.payload?.data.items ?? null,
    marketMeta: markets.payload?.meta ?? null,
    experimentMeta: experiments.payload?.meta ?? null,
    listingMeta: listings.payload?.meta ?? null,
    platformStats: platform.payload?.data ?? null,
    platformMeta: platform.payload?.meta ?? null,
    dataHealth: health.payload?.data ?? null,
    healthMeta: health.payload?.meta ?? null,
    currentMarkets: listings.payload ? listings.payload.meta.current_market_count ?? listings.payload.meta.tracked_market_count ?? 0 : null,
    historicalMarkets: listings.payload ? listings.payload.meta.historical_market_count ?? listings.payload.meta.tracked_market_count ?? 0 : null,
    newListings: listings.payload ? listings.payload.meta.event_counts?.FIRST_SEEN_BY_CARRYSCOPE ?? 0 : null,
    protocolVault: protocolVault.payload?.data ?? null,
    protocolVaultMeta: protocolVault.payload?.meta ?? null,
    platformHistory: platformHistory.payload?.data ?? null,
    platformHistoryMeta: platformHistory.payload?.meta ?? null,
    olpOverview: olpOverview.payload?.data ?? null,
    olpOverviewMeta: olpOverview.payload?.meta ?? null,
  };
  return {
    research,
    capture: includeCapture ? capture.payload?.data ?? null : null,
    listings: listings.payload,
    researchError,
  };
}

export async function prefetchMarketPage(view: MarketView) {
  const params = new URLSearchParams({
    platform: "Variational",
    limit: "50",
    sort: "gross_oi",
    order: "desc",
  });
  if (view === "swaps") params.set("instrument_type", "SWAP");
  const endpoint = view === "assets" ? "/api/v1/assets" : "/api/v1/markets";
  return serverApiGet<MarketApiPage>(`${endpoint}?${params}`);
}

export async function prefetchSwapCosts() {
  return serverApiGet<SwapCostPayload>("/api/v1/swap-costs");
}

export async function prefetchLongHold(requestedId?: string | null): Promise<{
  experiments: LongHoldExperimentRecord[];
  selected: string;
  detail: LongHoldExperimentRecord | null;
  error: string | null;
}> {
  const list = await serverApiGet<LongHoldPayload>("/api/v1/experiments/long-hold?limit=50");
  const experiments = list.payload?.data.items ?? [];
  const requested = requestedId && experiments.some(item => item.id === requestedId)
    ? requestedId
    : null;
  const selected = requested
    ?? experiments.find(item => item.status === "ACTIVE")?.id
    ?? experiments[0]?.id
    ?? "";
  if (!selected) return { experiments, selected, detail: null, error: list.error };
  const detail = await serverApiGet<LongHoldDetailPayload>(
    `/api/v1/experiments/long-hold/${encodeURIComponent(selected)}?include_series=false`,
  );
  return {
    experiments,
    selected,
    detail: detail.payload?.data ?? null,
    error: list.error ?? detail.error,
  };
}

export async function prefetchValueCapture(): Promise<ServerApiResult<CaptureData>> {
  const result = await serverApiGet<CapturePayload>("/api/v1/value-capture");
  return {
    payload: result.payload?.data ?? null,
    etag: result.etag,
    error: result.error,
    freshness: result.freshness,
    lastUpdatedAt: result.lastUpdatedAt,
  };
}

type Envelope<T> = { data: T; meta: Record<string, unknown> };

export async function prefetchOlpPage(view: OlpView): Promise<{ data: OlpOverviewInitialData | null; error: string | null }> {
  if (view === "overview") {
    const [overviewResult, tvlResult] = await Promise.allSettled([
      serverApiGet<Envelope<OlpOverview>>("/api/v1/olp/overview"),
      serverApiGet<Envelope<OlpMetricPoint[]>>("/api/v1/olp/tvl/history?days=30"),
    ] as const);
    const overview = settled(overviewResult);
    const tvl = settled(tvlResult);
    if (!overview.payload || !tvl.payload) return { data: null, error: overview.error ?? tvl.error ?? "API_UNAVAILABLE" };
    return { data: { view, overview: overview.payload.data, tvl: tvl.payload.data }, error: null };
  }
  if (view === "olp") {
    const [overviewResult, tvlResult, flowsResult] = await Promise.allSettled([
      serverApiGet<Envelope<OlpOverview>>("/api/v1/olp/overview"),
      serverApiGet<Envelope<OlpMetricPoint[]>>("/api/v1/olp/tvl/history?days=30"),
      serverApiGet<Envelope<OlpMetricPoint[]>>("/api/v1/olp/flows?days=30"),
    ] as const);
    const overview = settled(overviewResult);
    const tvl = settled(tvlResult);
    const flows = settled(flowsResult);
    if (!overview.payload || !tvl.payload || !flows.payload) return { data: null, error: overview.error ?? tvl.error ?? flows.error ?? "API_UNAVAILABLE" };
    return { data: { view, overview: overview.payload.data, tvl: tvl.payload.data, flows: flows.payload.data }, error: null };
  }
  if (view === "exposure") {
    const [overviewResult, riskResult, marketsResult, historyResult] = await Promise.allSettled([
      serverApiGet<Envelope<OlpOverview>>("/api/v1/olp/overview"),
      serverApiGet<Envelope<Risk>>("/api/v1/olp/risk"),
      serverApiGet<Envelope<CursorPage<RiskMarket>>>("/api/v1/olp/risk/markets?limit=50"),
      serverApiGet<Envelope<OlpMetricPoint[]>>("/api/v1/olp/risk/history?days=30"),
    ] as const);
    const overview = settled(overviewResult);
    const risk = settled(riskResult);
    const markets = settled(marketsResult);
    const history = settled(historyResult);
    if (!overview.payload || !risk.payload || !markets.payload || !history.payload) return { data: null, error: overview.error ?? risk.error ?? markets.error ?? history.error ?? "API_UNAVAILABLE" };
    return { data: { view, overview: overview.payload.data, risk: risk.payload.data, markets: markets.payload.data.items, riskHistory: history.payload.data }, error: null };
  }
  const [overviewResult, poolsResult] = await Promise.allSettled([
    serverApiGet<Envelope<OlpOverview>>("/api/v1/olp/overview"),
    serverApiGet<Envelope<CursorPage<Pool>>>("/api/v1/olp/pools?limit=50&sort=balance"),
  ] as const);
  const overview = settled(overviewResult);
  const pools = settled(poolsResult);
  if (!overview.payload || !pools.payload) return { data: null, error: overview.error ?? pools.error ?? "API_UNAVAILABLE" };
  return { data: { view, overview: overview.payload.data, pools: pools.payload.data.items, poolPage: pools.payload.data.page }, error: null };
}
