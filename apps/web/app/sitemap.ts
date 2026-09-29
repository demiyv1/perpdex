import type { MetadataRoute } from "next";
import { hasActivePartnerLinks } from "@/lib/partner-links";
import { localizedPath } from "@/lib/seo";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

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

export default function sitemap(): MetadataRoute.Sitemap {
  return routes.flatMap(path => (["zh", "en"] as const).map(locale => ({
    url: `${siteUrl}${localizedPath(path, locale)}`,
    alternates: {
      languages: {
        "zh-CN": `${siteUrl}${localizedPath(path, "zh")}`,
        en: `${siteUrl}${localizedPath(path, "en")}`,
        "x-default": `${siteUrl}${localizedPath(path, "zh")}`,
      },
    },
  })));
}
