import type { MetadataRoute } from "next";
import { hasActivePartnerLinks } from "@/lib/partner-links";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

const routes = [
  ["", "daily", 1],
  ["/buybacks", "daily", 0.9],
  ["/dex/variational", "daily", 0.9],
  ["/dex/variational/markets", "hourly", 0.9],
  ["/dex/variational/listings", "hourly", 0.8],
  ["/dex/variational/olp", "hourly", 0.9],
  ["/dex/variational/treasury", "daily", 0.8],
  ["/dex/variational/data-health", "hourly", 0.6],
  ["/dex/hyperliquid", "daily", 0.7],
  ["/dex/hyperliquid/executions", "daily", 0.6],
  ["/dex/aster", "daily", 0.7],
  ["/dex/lighter", "daily", 0.7],
  ["/experiments/long-hold", "hourly", 0.8],
  ["/methodology", "weekly", 0.7],
  ["/disclaimer", "monthly", 0.3],
  ["/privacy", "monthly", 0.3],
  ["/terms", "monthly", 0.3],
  ["/data-corrections", "monthly", 0.3],
  ...(hasActivePartnerLinks ? [["/partners", "monthly", 0.3] as const] : []),
] as const;

export default function sitemap(): MetadataRoute.Sitemap {
  return routes.map(([path, changeFrequency, priority]) => ({
    url: `${siteUrl}${path}`,
    changeFrequency,
    priority,
  }));
}
