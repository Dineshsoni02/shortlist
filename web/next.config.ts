import type { NextConfig } from "next";

// The browser talks only to this origin; /api is passed on to the Python API.
// Next.js reads this at build time, so a new API address means a new build.
const api = process.env.API_URL ?? "http://127.0.0.1:8020";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // Compression would hold back the progress stream.
  compress: false,
  turbopack: {
    rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default nextConfig;
