"use client";

import { useEffect, useRef } from "react";

const DEFAULT_INTERVAL_MS = 60_000;

/** Poll only while the page is visible. Missing SSR data is fetched immediately. */
export function useVisiblePolling(
  refresh: () => void | Promise<void>,
  hasInitialData: boolean,
  intervalMs = DEFAULT_INTERVAL_MS,
) {
  const refreshRef = useRef(refresh);
  const lastAttemptRef = useRef(0);
  const runningRef = useRef(false);

  useEffect(() => {
    refreshRef.current = refresh;
  }, [refresh]);

  useEffect(() => {
    let disposed = false;
    const run = async () => {
      if (disposed || runningRef.current || document.visibilityState === "hidden") return;
      runningRef.current = true;
      lastAttemptRef.current = Date.now();
      try {
        await refreshRef.current();
      } finally {
        runningRef.current = false;
      }
    };
    if (hasInitialData) lastAttemptRef.current = Date.now();
    else void run();
    const timer = window.setInterval(() => void run(), intervalMs);
    const onVisibilityChange = () => {
      if (
        document.visibilityState === "visible"
        && Date.now() - lastAttemptRef.current >= intervalMs
      ) void run();
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      disposed = true;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, [hasInitialData, intervalMs]);
}
