import { describe, expect, it } from "vitest";

import { decodeSegment } from "@/lib/route-params";

describe("decodeSegment", () => {
  it("decodes an encoded segment once", () => {
    expect(decodeSegment("soil%20science")).toBe("soil science");
    expect(decodeSegment("%E0%A4%95%E0%A5%83%E0%A4%B7%E0%A4%BF")).toBe("कृषि");
    expect(decodeSegment("%2525")).toBe("%25");
  });

  it("gives null for malformed encoding instead of throwing", () => {
    expect(decodeSegment("%")).toBeNull();
    expect(decodeSegment("%E0%A4")).toBeNull();
    expect(decodeSegment("%zz")).toBeNull();
  });
});
