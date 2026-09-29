import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  experimental: {
    optimizePackageImports: ["echarts"],
  },
  async redirects() {
    return [{ source: "/favicon.ico", destination: "/brand-icon-48.png", permanent: true }];
  },
  async rewrites() {
    if (process.env.NEXT_PUBLIC_API_BASE_URL) return [];
    const apiBase = process.env.API_INTERNAL_BASE_URL ?? "http://127.0.0.1:8000";
    return [
      { source: "/api/:path*", destination: `${apiBase}/api/:path*` },
      { source: "/health/:path*", destination: `${apiBase}/health/:path*` },
    ];
  },
};

export default nextConfig;
