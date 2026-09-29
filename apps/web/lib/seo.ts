import type { Metadata } from "next";
import { headers } from "next/headers";

export type SeoLocale = "zh" | "en";

const siteUrl = (process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io").replace(/\/$/, "");

// Social crawlers such as X cache preview images aggressively by URL. Keep the
// filename versioned whenever the artwork changes so a rebrand is re-fetched.
export const socialPreviewImage = "/perpdex-data-research-og-20260930.png";

export async function requestLocale(): Promise<SeoLocale> {
  return (await headers()).get("x-perpdex-locale") === "en" ? "en" : "zh";
}

export function localizedPath(path: string, locale: SeoLocale): string {
  const normalized = path === "" ? "/" : path.startsWith("/") ? path : `/${path}`;
  if (locale === "zh") return normalized;
  return normalized === "/" ? "/en" : `/en${normalized}`;
}

type LocalizedMetadataInput = {
  path: string;
  zhTitle: string;
  enTitle: string;
  zhDescription: string;
  enDescription: string;
  noindex?: boolean;
  absoluteTitle?: boolean;
};

export async function localizedMetadata({
  path,
  zhTitle,
  enTitle,
  zhDescription,
  enDescription,
  noindex = false,
  absoluteTitle = false,
}: LocalizedMetadataInput): Promise<Metadata> {
  const locale = await requestLocale();
  const title = locale === "zh" ? zhTitle : enTitle;
  const description = locale === "zh" ? zhDescription : enDescription;
  const canonical = localizedPath(path, locale);
  const languages = {
    "zh-CN": localizedPath(path, "zh"),
    en: localizedPath(path, "en"),
    "x-default": localizedPath(path, "zh"),
  };

  return {
    title: absoluteTitle ? { absolute: title } : title,
    description,
    alternates: { canonical, languages },
    robots: noindex ? { index: false, follow: false } : undefined,
    openGraph: {
      type: "website",
      url: canonical,
      siteName: "perpdex.io",
      locale: locale === "zh" ? "zh_CN" : "en_US",
      alternateLocale: locale === "zh" ? ["en_US"] : ["zh_CN"],
      title,
      description,
      images: [{
        url: socialPreviewImage,
        width: 1200,
        height: 630,
        alt: locale === "zh"
          ? "perpdex.io：永续合约协议数据与独立研究"
          : "perpdex.io: perpetual DEX data and independent research",
      }],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
      creator: "@0xkuncai",
      images: [socialPreviewImage],
    },
  };
}

export function breadcrumbSchema(
  items: Array<{ name: string; path: string }>,
  locale: SeoLocale,
) {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map((item, index) => ({
      "@type": "ListItem",
      position: index + 1,
      name: item.name,
      item: `${siteUrl}${localizedPath(item.path, locale)}`,
    })),
  };
}
