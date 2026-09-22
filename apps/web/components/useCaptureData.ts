"use client";
import { useEffect, useState } from "react";
import type { CapturePlatform } from "@/lib/dex";

export function useCaptureData(enabled = true) {
  const [platforms, setPlatforms] = useState<CapturePlatform[]>([]);
  const [error, setError] = useState(false);
  const [loading, setLoading] = useState(enabled);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    fetch(`${process.env.NEXT_PUBLIC_API_BASE_URL ?? ""}/api/v1/value-capture`, { signal: controller.signal, cache: "no-store" })
      .then(async response => { if (!response.ok) throw Error(); return response.json(); })
      .then(result => { setPlatforms(result.data.platforms); setError(false); setLoading(false); })
      .catch(() => { if (!controller.signal.aborted) { setError(true); setLoading(false); } });
    return () => controller.abort();
  }, [enabled, revision]);
  return { platforms, loading, error, refresh: () => { setLoading(true); setRevision(value => value + 1); } };
}
