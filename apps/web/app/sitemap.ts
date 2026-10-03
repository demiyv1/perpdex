import type { MetadataRoute } from "next";
import { hasActivePartnerLinks } from "@/lib/partner-links";
import { localizedPath } from "@/lib/seo";
import { getMonthlyResearchReports } from "@/lib/monthly-research";
import { getResearchArticles } from "@/lib/research";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

export const revalidate = 86400;

const routes = [
  "/",
  "/about",
  "/buybacks",
  "/dex/variational",
  "/dex/variational/markets",
  "/dex/variational/swap-costs",
  "/dex/variational/listings",
  "/dex/variational/settlements",
  "/dex/variational/onchain",
  "/dex/variational/onchain/olp",
  "/dex/variational/onchain/exposure",
  "/dex/variational/treasury",
  "/dex/variational/data-health",
  "/dex/hyperliquid",
  "/dex/hyperliquid/executions",
  "/dex/aster",
  "/dex/lighter",
  "/experiments/long-hold",
  "/methodology",
  "/research",
  "/research/monthly",
  "/research/thematic",
  "/author/0xkuncai",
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
  "/dex/variational/swap-costs",
  "/dex/variational/listings",
  "/dex/variational/settlements",
  "/dex/variational/onchain",
  "/dex/variational/onchain/olp",
  "/dex/variational/onchain/exposure",
  "/dex/variational/treasury",
  "/dex/variational/data-health",
  "/dex/hyperliquid",
  "/dex/hyperliquid/executions",
  "/dex/aster",
  "/dex/lighter",
  "/experiments/long-hold",
]);

const staticLastModified = new Date("2026-09-29T00:00:00.000Z");
const routeLastModified = new Map<string, Date>([
  ["/research", new Date("2026-10-02T00:00:00.000Z")],
  ["/research/monthly", new Date("2026-10-02T00:00:00.000Z")],
  ["/research/thematic", new Date("2026-10-02T00:00:00.000Z")],
]);

function utcDayStart(): Date {
  const now = new Date();
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
}

export default function sitemap(): MetadataRoute.Sitemap {
  const liveLastModified = utcDayStart();
  const staticRoutes = routes.flatMap(path => (["zh", "en"] as const).map(locale => ({
    url: `${siteUrl}${localizedPath(path, locale)}`,
    lastModified: liveRoutes.has(path) ? liveLastModified : routeLastModified.get(path) ?? staticLastModified,
    alternates: {
      languages: {
        "zh-CN": `${siteUrl}${localizedPath(path, "zh")}`,
        en: `${siteUrl}${localizedPath(path, "en")}`,
        "x-default": `${siteUrl}${localizedPath(path, "zh")}`,
      },
    },
  })));
  const articles = getResearchArticles().map(article => ({
    url: `${siteUrl}/research/${article.slug}`,
    lastModified: new Date(`${article.updated}T00:00:00.000Z`),
    alternates: {
      languages: {
        "zh-CN": `${siteUrl}/research/${article.slug}`,
        "x-default": `${siteUrl}/research/${article.slug}`,
      },
    },
  }));
  const monthlyReports = getMonthlyResearchReports().map(report => ({
    url: `${siteUrl}${report.href}`,
    lastModified: new Date(`${report.updated}T00:00:00.000Z`),
    alternates: {
      languages: {
        "zh-CN": `${siteUrl}${report.href}`,
        "x-default": `${siteUrl}${report.href}`,
      },
    },
  }));
  return [...staticRoutes, ...articles, ...monthlyReports];
}
