"use client";

import { useEffect, useState } from "react";
import { usePathname } from "next/navigation";
import { LocalizedLink as Link } from "./LocalizedLink";
import { useLanguage } from "./Language";

export function OnchainNavigation() {
  const pathname = usePathname();
  const { pick } = useLanguage();
  const [hash, setHash] = useState("");

  useEffect(() => {
    const syncHash = () => setHash(window.location.hash);
    syncHash();
    window.addEventListener("hashchange", syncHash);
    return () => window.removeEventListener("hashchange", syncHash);
  }, [pathname]);

  const normalizedPath = pathname.replace(/^\/en(?=\/|$)/, "");
  const overviewActive = normalizedPath.endsWith("/onchain") && hash !== "#methodology";
  const methodologyActive = normalizedPath.endsWith("/onchain") && hash === "#methodology";

  return <nav className="olp-tabs olp-route-tabs" aria-label={pick("链上核验页面", "On-chain verification pages")}>
    <Link href="/dex/variational/onchain" aria-current={overviewActive ? "page" : undefined}>{pick("总览", "Overview")}</Link>
    <Link href="/dex/variational/onchain/olp" aria-current={normalizedPath.endsWith("/onchain/olp") ? "page" : undefined}>{pick("OLP 资金核验", "OLP Capital Verification")}</Link>
    <Link href="/dex/variational/onchain/exposure" aria-current={normalizedPath.endsWith("/onchain/exposure") ? "page" : undefined}>{pick("风险敞口", "Exposure")}</Link>
    <Link href="/dex/variational/onchain#methodology" aria-current={methodologyActive ? "location" : undefined}>{pick("方法说明", "Methodology")}</Link>
  </nav>;
}
