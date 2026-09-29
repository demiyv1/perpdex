import type { MetadataRoute } from "next";
import { hasActivePartnerLinks } from "@/lib/partner-links";
import { localizedPath } from "@/lib/seo";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

export const revalidate = 86400;

const routes = [
  "/",
  "/about",
  "/buybacks",
  "/dex/variational",
  "/dex/variational/markets",
  "/dex/variational/listings",
  "/dex/variational/olp",
  "/dex/variational/treasury",
  "/dex/variational/data-health",
  "/dex/hyperliquid",
  "/dex/hyperliquid/executions",
  "/dex/aster",
  "/dex/lighter",
  "/experiments/long-hold",
  "/methodology",
  "/disclaimer",
  "/privacy",
  "/terms",
  "/data-corrections",
  ...(hasActivePartnerLinks ? ["/partners"] : []),
] as const;

const liveRoutes = new Set([
  "/",
  "/buybacks",
  "/dex/variational",
  "/dex/variational/markets",
  "/dex/variational/listings",
  "/dex/variational/olp",
  "/dex/variational/treasury",
  "/dex/variational/data-health",
  "/dex/hyperliquid",
  "/dex/hyperliquid/executions",
  "/dex/aster",
  "/dex/lighter",
  "/experiments/long-hold",
]);

const staticLastModified = new Date("2026-09-29T00:00:00.000Z");

function utcDayStart(): Date {
  const now = new Date();
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
}

export default function sitemap(): MetadataRoute.Sitemap {
  const liveLastModified = utcDayStart();
  return routes.flatMap(path => (["zh", "en"] as const).map(locale => ({
    url: `${siteUrl}${localizedPath(path, locale)}`,
    lastModified: liveRoutes.has(path) ? liveLastModified : staticLastModified,
    alternates: {
      languages: {
        "zh-CN": `${siteUrl}${localizedPath(path, "zh")}`,
        en: `${siteUrl}${localizedPath(path, "en")}`,
        "x-default": `${siteUrl}${localizedPath(path, "zh")}`,
      },
    },
  })));
}
