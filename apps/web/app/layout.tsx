import type { Metadata } from "next";
import "./globals.css";
import "./studio.css";
import "./dex.css";
import { AppShell } from "@/components/AppShell";
import { LanguageProvider } from "@/components/Language";

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL ?? "http://localhost:3000"),
  title: { default: "CarryScope · 跨平台衍生品研究 / Cross-Venue Derivatives Research", template: "%s · CarryScope" },
  description: "Variational 近实时市场结构与可追溯跨平台衍生品持仓成本研究看板。Near-real-time market structure and auditable cross-venue holding-cost research.",
  icons: {
    icon: [{ url: "/icon.svg", type: "image/svg+xml" }],
    shortcut: "/icon.svg",
  },
  robots: { index: false, follow: false },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="zh-CN"><body><LanguageProvider><AppShell>{children}</AppShell></LanguageProvider></body></html>;
}
