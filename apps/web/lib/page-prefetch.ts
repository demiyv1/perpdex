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
import type { CursorPage, OlpMetricPoint, OlpOverview, OlpOverviewInitialData, OlpView, Pool, Risk, RiskMarket } from "@/components/OlpMonitor";
import type { ProtocolOverviewInitialData } from "@/components/ProtocolOverviewContent";
import type { CaptureData, CapturePayload } from "@/components/useCaptureData";
import { serverApiGet, type ServerApiResult } from "./server-api";

function settled<T>(result: PromiseSettledResult<ServerApiResult<T>>): ServerApiResult<T> {
  return result.status === "fulfilled"
    ? result.value
    : { payload: null, etag: null, error: "API_UNAVAILABLE" };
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
      : Promise.resolve({ payload: null, etag: null, error: null }),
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
  let research: ResearchSnapshot | null = null;
  if (
    markets.payload && experiments.payload && listings.payload && platform.payload
    && health.payload && protocolVault.payload && platformHistory.payload && olpOverview.payload
  ) {
    research = {
      markets: markets.payload.data.items,
      experiments: experiments.payload.data.items,
      marketMeta: markets.payload.meta,
      experimentMeta: experiments.payload.meta,
      listingMeta: listings.payload.meta,
      platformStats: platform.payload.data,
      platformMeta: platform.payload.meta,
      dataHealth: health.payload.data,
      healthMeta: health.payload.meta,
      currentMarkets: listings.payload.meta.current_market_count ?? listings.payload.meta.tracked_market_count ?? 0,
      historicalMarkets: listings.payload.meta.historical_market_count ?? listings.payload.meta.tracked_market_count ?? 0,
      newListings: listings.payload.meta.event_counts?.FIRST_SEEN_BY_CARRYSCOPE ?? 0,
      protocolVault: protocolVault.payload.data,
      protocolVaultMeta: protocolVault.payload.meta,
      platformHistory: platformHistory.payload.data,
      platformHistoryMeta: platformHistory.payload.meta,
      olpOverview: olpOverview.payload.data,
      olpOverviewMeta: olpOverview.payload.meta,
    };
  }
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

export async function prefetchValueCapture(): Promise<ServerApiResult<CaptureData>> {
  const result = await serverApiGet<CapturePayload>("/api/v1/value-capture");
  return {
    payload: result.payload?.data ?? null,
    etag: result.etag,
    error: result.error,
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
