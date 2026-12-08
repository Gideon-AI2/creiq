// The browser calls /api on the web origin and Next proxies it to the API, so no CORS setup or
// public API hostname is needed. Rewrites are fixed at build time for `next start`.
const apiOrigin = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;
