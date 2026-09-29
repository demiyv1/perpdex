export type ServerApiResult<T> = {
  payload: T | null;
  etag: string | null;
  error: string | null;
};

const DEFAULT_API_BASE = "http://127.0.0.1:8000";
const SERVER_FETCH_TIMEOUT_MS = 5_000;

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
      return { payload: null, etag: null, error: `API_${response.status}` };
    }
    return {
      payload: await response.json() as T,
      etag: response.headers.get("etag"),
      error: null,
    };
  } catch (error) {
    return {
      payload: null,
      etag: null,
      error: error instanceof Error && error.name === "AbortError"
        ? "API_TIMEOUT"
        : "API_UNAVAILABLE",
    };
  } finally {
    clearTimeout(timeout);
  }
}
