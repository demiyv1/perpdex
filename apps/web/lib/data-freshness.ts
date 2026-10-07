export type DataFreshness = {
  status: "FRESH" | "STALE" | "UNAVAILABLE";
  lastUpdatedAt: string | null;
  ageMs: number | null;
};

type TimestampMeta = {
  freshness_status?: unknown;
  last_updated_at?: unknown;
  source_timestamp?: unknown;
  as_of?: unknown;
  retrieved_at?: unknown;
} | null | undefined;

export function dataFreshness(meta: TimestampMeta, maxAgeMs = 5 * 60_000): DataFreshness {
  const raw = [meta?.last_updated_at, meta?.source_timestamp, meta?.as_of, meta?.retrieved_at]
    .find((value): value is string => typeof value === "string" && value.length > 0) ?? null;
  if (!raw) return { status: "UNAVAILABLE", lastUpdatedAt: null, ageMs: null };
  const timestamp = new Date(raw);
  if (Number.isNaN(timestamp.valueOf())) return { status: "UNAVAILABLE", lastUpdatedAt: raw, ageMs: null };
  const ageMs = Math.max(0, Date.now() - timestamp.valueOf());
  const forcedStale = meta?.freshness_status === "STALE";
  return {
    status: forcedStale || ageMs > maxAgeMs ? "STALE" : "FRESH",
    lastUpdatedAt: timestamp.toISOString(),
    ageMs,
  };
}

export function utcTimestamp(value: string | null | undefined): string {
  if (!value) return "N/A";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf())
    ? "N/A"
    : `${parsed.toISOString().slice(0, 19).replace("T", " ")} UTC`;
}
