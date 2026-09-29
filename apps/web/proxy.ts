import type { NextRequest } from "next/server";
import { NextResponse } from "next/server";
import { stripEnglishPrefix } from "@/lib/i18n";

const STATIC_HTML_CACHE_CONTROL = "public, max-age=0, s-maxage=300, stale-while-revalidate=86400";
const DATA_HTML_CACHE_CONTROL = "public, max-age=0, s-maxage=60, stale-while-revalidate=300";

function cacheable(response: NextResponse, publicPath: string): NextResponse {
  const containsLiveData = publicPath === "/" || publicPath === "/buybacks" || publicPath.startsWith("/dex/");
  response.headers.set("Cache-Control", containsLiveData ? DATA_HTML_CACHE_CONTROL : STATIC_HTML_CACHE_CONTROL);
  return response;
}

export function proxy(request: NextRequest) {
  const pathname = request.nextUrl.pathname;
  if (/^(?:\/en){2,}(?=\/|$)/.test(pathname)) {
    const logicalPath = stripEnglishPrefix(pathname);
    const canonicalUrl = request.nextUrl.clone();
    canonicalUrl.pathname = logicalPath === "/" ? "/en" : `/en${logicalPath}`;
    return NextResponse.redirect(canonicalUrl, 308);
  }
  const englishPath = pathname === "/en" || pathname.startsWith("/en/");
  const english = englishPath || request.headers.get("x-perpdex-locale") === "en";
  const publicPath = englishPath ? pathname.slice(3) || "/" : pathname;
  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-perpdex-locale", english ? "en" : "zh");
  if (!requestHeaders.has("x-perpdex-path")) requestHeaders.set("x-perpdex-path", pathname);

  if (!englishPath) return cacheable(NextResponse.next({ request: { headers: requestHeaders } }), publicPath);

  const rewriteUrl = request.nextUrl.clone();
  rewriteUrl.pathname = publicPath;
  return cacheable(NextResponse.rewrite(rewriteUrl, { request: { headers: requestHeaders } }), publicPath);
}

export const config = {
  matcher: [
    "/((?!api(?:/|$)|health(?:/|$)|docs(?:/|$)|openapi\\.json$|_next(?:/|$)|favicon\\.ico$|icon\\.svg$|brand-icon-|apple-touch-icon\\.png$|opengraph-image\\.png$|robots\\.txt$|sitemap\\.xml$|manifest\\.webmanifest$).*)",
  ],
};
