"use client";
import { useEffect, useState } from "react";
import type { CapturePlatform, VariationalBusinessData } from "@/lib/dex";

export function useCaptureData(enabled = true) {
  const [platforms, setPlatforms] = useState<CapturePlatform[]>([]);
  const [variationalBusiness, setVariationalBusiness] = useState<VariationalBusinessData | null>(null);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(enabled);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    let disposed = false;
    const timeout = window.setTimeout(() => controller.abort(), 10_000);
    fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}/api/v1/value-capture`, { signal: controller.signal, cache: "no-store" })
      .then(async response => { if (!response.ok) throw Error(); return response.json(); })
      .then(result => { if (!disposed) { setPlatforms(result.data.platforms); setVariationalBusiness(result.data.variational_business ?? null); setError(false); setLoading(false); } })
      .catch(() => { if (!disposed) { setError(true); setLoading(false); } })
      .finally(() => window.clearTimeout(timeout));
    return () => { disposed = true; window.clearTimeout(timeout); controller.abort(); };
  }, [enabled, revision]);
  return { platforms, variationalBusiness, loading, error, refresh: () => { setLoading(true); setRevision(value => value + 1); } };
}
