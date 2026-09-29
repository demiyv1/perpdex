import { permanentRedirect } from "next/navigation";
import { localizedPath, requestLocale } from "@/lib/seo";

export default async function DataHealthPage() {
  const locale = await requestLocale();
  permanentRedirect(localizedPath("/dex/variational/data-health", locale));
}
