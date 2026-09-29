"use client";
import { useCallback, useEffect, useState } from "react";
import type { CapturePlatform, VariationalBusinessData } from "@/lib/dex";
import { cachedApiFetch } from "@/lib/api-cache";
import { useVisiblePolling } from "./useVisiblePolling";

export type StoragePolicy = {
  display_days: number;
  database_retention_days: number;
  raw_evidence_retention_days: number;
  policy: string;
};

export type CaptureData = {
  platforms: CapturePlatform[];
  variational_business: VariationalBusinessData | null;
  storage_policy: StoragePolicy | null;
};

export type CapturePayload = { data: CaptureData; meta: Record<string, unknown> };

export function useCaptureData(enabled = true, initialData: CaptureData | null = null) {
  const [platforms, setPlatforms] = useState<CapturePlatform[]>(initialData?.platforms ?? []);
  const [variationalBusiness, setVariationalBusiness] = useState<VariationalBusinessData | null>(initialData?.variational_business ?? null);
  const [storagePolicy, setStoragePolicy] = useState<StoragePolicy | null>(initialData?.storage_policy ?? null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(enabled && initialData === null);
  const [revision, setRevision] = useState(0);
  const load = useCallback(async () => {
    if (!enabled) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10_000);
    await cachedApiFetch(`${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}/api/v1/value-capture`, { signal: controller.signal }, { preferCache: false, maxStaleMs: 15 * 60 * 1000 })
      .then(async response => { if (!response.ok) throw Error(); return response.json(); })
      .then(result => { setPlatforms(result.data.platforms); setVariationalBusiness(result.data.variational_business ?? null); setStoragePolicy(result.data.storage_policy ?? null); setError(false); setLoading(false); })
      .catch(() => { setError(true); setLoading(false); })
      .finally(() => window.clearTimeout(timeout));
  }, [enabled]);
  useVisiblePolling(load, !enabled || initialData !== null);
  useEffect(() => {
    if (!enabled || revision === 0) return;
    void load();
  }, [enabled, load, revision]);
  return { platforms, variationalBusiness, storagePolicy, loading, error, refresh: () => { setLoading(true); setRevision(value => value + 1); } };
}
