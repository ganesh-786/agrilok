import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import nextConfig from "../next.config";
import vercelImageLoader from "./vercel-image-loader";

describe("Vercel image loader", () => {
  it("asks Vercel's image service for the photograph at the requested width", () => {
    const url = vercelImageLoader({ src: "/_next/static/media/paddy.abc.jpg", width: 480 });
    expect(url).toBe("/_vercel/image?url=%2F_next%2Fstatic%2Fmedia%2Fpaddy.abc.jpg&w=480&q=75");
  });

  // Vercel refuses a width or quality its `images` block does not list, so a
  // width added to next.config.ts alone would break that photograph on Vercel.
  it("only asks for widths and qualities vercel.json allows", () => {
    const vercel = JSON.parse(readFileSync(join(__dirname, "../../../vercel.json"), "utf8")) as {
      images: { sizes: number[]; qualities: number[] };
    };
    const widths = [
      ...(nextConfig.images?.deviceSizes ?? []),
      ...(nextConfig.images?.imageSizes ?? []),
    ].sort((a, b) => a - b);
    expect(vercel.images.sizes).toEqual(widths);
    expect(vercel.images.qualities).toContain(75);
  });
});
