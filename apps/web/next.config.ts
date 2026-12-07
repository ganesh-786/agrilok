import type { NextConfig } from "next";

// Security headers that do not depend on the request. The Content Security
// Policy needs a fresh nonce per request, so it is set in proxy.ts instead.
const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), interest-cohort=()",
  },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  // HTTPS only, for two years, once a browser has seen the site over HTTPS.
  // Many hosts add this themselves; sent here so it does not depend on the
  // host, which is not chosen yet. Browsers ignore it over plain HTTP. Not in
  // development, so a local HTTPS server never pins localhost. No `preload`:
  // that is a commitment to browsers' built-in lists, made once the domain is.
  ...(process.env.NODE_ENV === "production"
    ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }]
    : []),
];

// Vercel packages the app itself and resizes the images with its own service,
// so the two settings below are for the Dockerfile only. Left on there, the
// second would add 20 MB of image libraries to the functions. The resizing is
// set up in vercel.json and asked for by lib/vercel-image-loader.ts.
const onVercel = process.env.VERCEL === "1";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  // Playwright and local Android-device testing use the loopback address
  // explicitly; allow it to receive Turbopack's development resources.
  allowedDevOrigins: ["127.0.0.1"],
  // The development badge sits in a corner of the screen, and on a phone every
  // corner of this app is a control: at 390px wide it covered the Home tab of
  // the bottom navigation and swallowed the tap. Compile and runtime errors
  // are still shown without it.
  devIndicators: false,
  // A self-contained server bundle for the Dockerfile.
  output: onVercel ? undefined : "standalone",
  // The file tracer copies sharp's native addon but, on Windows, not the
  // libvips library it loads, so resizing fails and every photograph is sent
  // as the full-size original (500 kB for a 400px slot). Include sharp's
  // platform packages whole, whatever the build machine.
  outputFileTracingIncludes: onVercel ? undefined : { "/*": ["./node_modules/@img/**/*"] },
  images: {
    // AVIF first: the smallest files for phones on slow connections. Widths
    // stop at 1280 because no photograph here is shown wider than half a page.
    formats: ["image/avif", "image/webp"],
    deviceSizes: [360, 480, 640, 828, 1080, 1280],
    imageSizes: [96, 160, 256, 384],
    minimumCacheTTL: 60 * 60 * 24 * 30,
    // On Vercel the /_next/image route does not exist for a Services project;
    // see lib/vercel-image-loader.ts. The widths above must match `sizes` in
    // vercel.json.
    ...(onVercel ? { loader: "custom" as const, loaderFile: "./lib/vercel-image-loader.ts" } : {}),
  },
  async headers() {
    return [
      { source: "/(.*)", headers: securityHeaders },
      {
        // The service worker must always be re-checked, or a fix to it would
        // not reach phones that already have the old one.
        source: "/service-worker.js",
        headers: [
          { key: "Content-Type", value: "application/javascript; charset=utf-8" },
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Service-Worker-Allowed", value: "/" },
        ],
      },
    ];
  },
};

export default nextConfig;
