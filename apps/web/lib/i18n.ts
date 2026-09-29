export type LocalizedText = string | { zh: string; en: string };

export const bi = (zh: string, en: string): LocalizedText => ({ zh, en });

export function stripEnglishPrefix(pathname: string): string {
  const normalized = pathname.replace(/^(?:\/en)+(?=\/|$)/, "");
  return normalized || "/";
}

export function languageToggleTarget(pathname: string): { locale: "zh" | "en"; pathname: string } {
  const isEnglishPath = pathname === "/en" || pathname.startsWith("/en/");
  const logicalPath = stripEnglishPrefix(pathname);
  if (isEnglishPath) return { locale: "zh", pathname: logicalPath };
  return {
    locale: "en",
    pathname: logicalPath === "/" ? "/en" : `/en${logicalPath}`,
  };
}
