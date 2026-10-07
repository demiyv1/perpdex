const CACHE_NAME = "varscope-public-api-v1";
const CACHE_TIMESTAMP_HEADER = "x-varscope-cached-at";
const DEFAULT_MAX_STALE_MS = 10 * 60 * 1000;

type CacheOptions = {
  preferCache?: boolean;
  maxStaleMs?: number;
};

const pendingRequests = new Map<string, Promise<Response>>();

function canUseCacheStorage(): boolean {
  return typeof window !== "undefined" && "caches" in window;
}

function cacheKey(input: RequestInfo | URL): Request {
  return new Request(input, { method: "GET" });
}

async function storeSuccessfulResponse(key: Request, response: Response): Promise<void> {
  if (!canUseCacheStorage() || !response.ok) return;
  const copy = response.clone();
  const headers = new Headers(copy.headers);
  headers.set(CACHE_TIMESTAMP_HEADER, String(Date.now()));
  const cached = new Response(await copy.arrayBuffer(), {
    status: copy.status,
    statusText: copy.statusText,
    headers,
  });
  await (await caches.open(CACHE_NAME)).put(key, cached);
}

async function fetchAndCache(input: RequestInfo | URL, init: RequestInit): Promise<Response> {
  const key = cacheKey(input);
  const requestKey = key.url;
  const existing = pendingRequests.get(requestKey);
  if (existing) return (await existing).clone();

  const pending = (async () => {
    const response = await fetch(input, { ...init, cache: "default" });
    await storeSuccessfulResponse(key, response);
    return response;
  })();
  pendingRequests.set(requestKey, pending);
  try {
    return (await pending).clone();
  } finally {
    pendingRequests.delete(requestKey);
  }
}

/**
 * Returns the most recent successful public API response immediately on repeat
 * visits, then refreshes it in the background. Scheduled refreshes can opt out
 * of the cached response while still updating the persistent last-success copy.
 */
export async function cachedApiFetch(
  input: RequestInfo | URL,
  init: RequestInit = {},
  options: CacheOptions = {},
): Promise<Response> {
  const preferCache = options.preferCache ?? true;
  const maxStaleMs = options.maxStaleMs ?? DEFAULT_MAX_STALE_MS;
  if (!canUseCacheStorage() || (init.method && init.method !== "GET")) {
    return fetch(input, { ...init, cache: "default" });
  }

  const key = cacheKey(input);
  const cache = await caches.open(CACHE_NAME);
  const cached = await cache.match(key);
  const cachedAt = Number(cached?.headers.get(CACHE_TIMESTAMP_HEADER));
  const cacheIsUsable = Boolean(
    cached
      && Number.isFinite(cachedAt)
      && cachedAt > 0
      && Date.now() - cachedAt <= maxStaleMs,
  );

  if (preferCache && cached && cacheIsUsable) {
    void fetchAndCache(input, init).catch(() => undefined);
    return cached;
  }

  try {
    return await fetchAndCache(input, init);
  } catch (error) {
    // A stale successful response is safer than replacing known-good research
    // data with a loading or N/A state. Callers surface its original timestamp
    // and derive STALE from age while the next visible-page refresh retries.
    if (cached) {
      const headers = new Headers(cached.headers);
      headers.set("x-perpdex-cache-status", "STALE");
      return new Response(await cached.clone().arrayBuffer(), {
        status: cached.status,
        statusText: cached.statusText,
        headers,
      });
    }
    throw error;
  }
}
