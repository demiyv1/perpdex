export type ServerApiResult<T> = {
  payload: T | null;
  etag: string | null;
  error: string | null;
  freshness: "FRESH" | "STALE" | "UNAVAILABLE";
  lastUpdatedAt: string | null;
};

const DEFAULT_API_BASE = "http://127.0.0.1:8000";
const SERVER_FETCH_TIMEOUT_MS = 5_000;

type LastKnownGood = {
  payload: unknown;
  etag: string | null;
  storedAt: string;
};

const globalForLastKnownGood = globalThis as typeof globalThis & {
  __perpdexServerLastKnownGood?: Map<string, LastKnownGood>;
};
const lastKnownGood = globalForLastKnownGood.__perpdexServerLastKnownGood
  ?? new Map<string, LastKnownGood>();
globalForLastKnownGood.__perpdexServerLastKnownGood = lastKnownGood;

function payloadTimestamp(payload: unknown, fallback: string | null = null): string | null {
  if (!payload || typeof payload !== "object") return fallback;
  const meta = "meta" in payload && payload.meta && typeof payload.meta === "object"
    ? payload.meta as Record<string, unknown>
    : null;
  for (const value of [meta?.source_timestamp, meta?.as_of, meta?.retrieved_at]) {
    if (typeof value === "string" && value) return value;
  }
  const data = "data" in payload && payload.data && typeof payload.data === "object"
    ? payload.data as Record<string, unknown>
    : null;
  return typeof data?.timestamp === "string" && data.timestamp ? data.timestamp : fallback;
}

function withFreshness<T>(payload: T, freshness: "FRESH" | "STALE", reason: string | null): T {
  if (!payload || typeof payload !== "object" || !("meta" in payload)) return payload;
  const record = payload as Record<string, unknown>;
  const meta = record.meta && typeof record.meta === "object"
    ? record.meta as Record<string, unknown>
    : {};
  return {
    ...record,
    meta: {
      ...meta,
      freshness_status: freshness,
      last_updated_at: payloadTimestamp(payload),
      ...(reason ? { stale_reason: reason } : {}),
    },
  } as T;
}

function internalApiUrl(path: string): URL {
  const base = (process.env.API_INTERNAL_BASE_URL ?? DEFAULT_API_BASE).replace(/\/$/, "");
  if (!path.startsWith("/")) throw new Error("SERVER_API_PATH_MUST_BE_ABSOLUTE");
  return new URL(`${base}${path}`);
}

/**
 * Read the private, container-network FastAPI origin during server rendering.
 * This helper deliberately disables the Next data cache: the rendered HTML has
 * its own short shared-cache policy, so a second cache would compound staleness.
 */
export async function serverApiGet<T>(path: string): Promise<ServerApiResult<T>> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), SERVER_FETCH_TIMEOUT_MS);
  try {
    const response = await fetch(internalApiUrl(path), {
      cache: "no-store",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });
    if (!response.ok) {
      const reason = `API_${response.status}`;
      const cached = lastKnownGood.get(path);
      if (cached) {
        const payload = withFreshness(cached.payload as T, "STALE", reason);
        return {
          payload,
          etag: cached.etag,
          error: `${reason}_USING_LAST_KNOWN_GOOD`,
          freshness: "STALE",
          lastUpdatedAt: payloadTimestamp(payload, cached.storedAt),
        };
      }
      return { payload: null, etag: null, error: reason, freshness: "UNAVAILABLE", lastUpdatedAt: null };
    }
    const rawPayload = await response.json() as T;
    const payload = withFreshness(rawPayload, "FRESH", null);
    const etag = response.headers.get("etag");
    const storedAt = new Date().toISOString();
    lastKnownGood.set(path, { payload, etag, storedAt });
    return {
      payload,
      etag,
      error: null,
      freshness: "FRESH",
      lastUpdatedAt: payloadTimestamp(payload, storedAt),
    };
  } catch (error) {
    const reason = error instanceof Error && error.name === "AbortError"
      ? "API_TIMEOUT"
      : "API_UNAVAILABLE";
    const cached = lastKnownGood.get(path);
    if (cached) {
      const payload = withFreshness(cached.payload as T, "STALE", reason);
      return {
        payload,
        etag: cached.etag,
        error: `${reason}_USING_LAST_KNOWN_GOOD`,
        freshness: "STALE",
        lastUpdatedAt: payloadTimestamp(payload, cached.storedAt),
      };
    }
    return {
      payload: null,
      etag: null,
      error: reason,
      freshness: "UNAVAILABLE",
      lastUpdatedAt: null,
    };
  } finally {
    clearTimeout(timeout);
  }
}
