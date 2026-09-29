import { permanentRedirect } from "next/navigation";
import { localizedPath, requestLocale } from "@/lib/seo";

export default async function MarketsLegacyPage({ searchParams }: { searchParams: Promise<{ view?: string }> }) {
  const locale = await requestLocale();
  const { view } = await searchParams;
  const query = view === "swaps" ? "?view=swaps" : view === "assets" ? "?view=assets" : "";
  permanentRedirect(`${localizedPath("/dex/variational/markets", locale)}${query}`);
}
