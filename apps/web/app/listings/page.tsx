import { permanentRedirect } from "next/navigation";
import { localizedPath, requestLocale } from "@/lib/seo";

export default async function ListingsLegacyPage() {
  const locale = await requestLocale();
  permanentRedirect(localizedPath("/dex/variational/listings", locale));
}
