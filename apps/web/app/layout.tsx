/* eslint-disable @next/next/next-script-for-ga -- GA4 requires the canonical site-wide tag directly in <head>. */
import type { Metadata } from "next";
import "./globals.css";
import "./dex.css";
import "./research.css";
import { AppShell } from "@/components/AppShell";
import { LanguageProvider } from "@/components/Language";
import { requestLocale, socialPreviewImage } from "@/lib/seo";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "https://perpdex.io"),
  applicationName: "perpdex.io",
  title: {
    default: "Perp DEX 数据研究：资金费率、OI 与协议收入｜perpdex.io",
    template: "%s｜perpdex.io",
  },
  description: "独立的 Perp DEX 数据与研究平台，追踪资金费率、未平仓合约、协议收入、价值捕获及链上核验。Independent perpetual DEX data and research.",
  authors: [{ name: "perpdex.io", url: "https://perpdex.io" }],
  creator: "perpdex.io",
  publisher: "perpdex.io",
  icons: {
    icon: [
      { url: "/icon.svg", type: "image/svg+xml", sizes: "any" },
      { url: "/brand-icon-48.png", type: "image/png", sizes: "48x48" },
      { url: "/brand-icon-192.png", type: "image/png", sizes: "192x192" },
    ],
    shortcut: "/brand-icon-48.png",
    apple: [{ url: "/apple-touch-icon.png", type: "image/png", sizes: "180x180" }],
  },
  openGraph: {
    type: "website",
    siteName: "perpdex.io",
    locale: "zh_CN",
    title: "perpdex.io｜永续合约协议数据与研究",
    description: "资金费率、OI、协议收入、价值捕获与链上核验，统一口径、明确来源。",
    images: [{ url: socialPreviewImage, width: 1200, height: 630, alt: "perpdex.io · Perpetual DEX Data & Independent Research" }],
  },
  twitter: {
    card: "summary_large_image",
    title: "perpdex.io｜永续合约协议数据与研究",
    description: "资金费率、OI、协议收入、价值捕获与链上核验。",
    creator: "@0xkuncai",
    images: [socialPreviewImage],
  },
  category: "finance",
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-image-preview": "large",
      "max-snippet": -1,
      "max-video-preview": -1,
    },
  },
};

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  const locale = await requestLocale();
  return (
    <html lang={locale === "zh" ? "zh-CN" : "en"}>
      <head>
        <script async src="https://www.googletagmanager.com/gtag/js?id=G-PH2FG7JXPK" />
        <script
          id="google-analytics"
          dangerouslySetInnerHTML={{
            __html: `window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
gtag('js', new Date());
gtag('config', 'G-PH2FG7JXPK');`,
          }}
        />
      </head>
      <body>
        <LanguageProvider key={locale} initialLocale={locale}>
          <AppShell>{children}</AppShell>
        </LanguageProvider>
      </body>
    </html>
  );
}
