import { describe, expect, it } from "vitest";

import { clientAddress } from "@/lib/client-address";

const h = (values: Record<string, string>) => new Headers(values);

describe("clientAddress", () => {
  it("prefers the address Vercel saw over anything the browser wrote", () => {
    expect(
      clientAddress(
        h({ "x-vercel-forwarded-for": "198.51.100.7", "x-forwarded-for": "203.0.113.1" }),
        true,
      ),
    ).toBe("198.51.100.7");
  });

  it("ignores Vercel's header on any other host, where a client can write it", () => {
    expect(
      clientAddress(
        h({ "x-vercel-forwarded-for": "203.0.113.1", "x-forwarded-for": "198.51.100.7" }),
        false,
      ),
    ).toBe("198.51.100.7");
  });

  it("takes the entry the nearest proxy appended, not the client's own", () => {
    expect(clientAddress(h({ "x-forwarded-for": "203.0.113.1, 203.0.113.2, 198.51.100.7" }))).toBe(
      "198.51.100.7",
    );
  });

  it("gives the same address however the browser rotates its own entry", () => {
    const seen = new Set(
      ["10.0.0.1", "10.0.0.2", "10.0.0.3"].map((spoof) =>
        clientAddress(h({ "x-forwarded-for": `${spoof}, 198.51.100.7` })),
      ),
    );
    expect([...seen]).toEqual(["198.51.100.7"]);
  });

  it("falls back to x-real-ip, then to one shared bucket", () => {
    expect(clientAddress(h({ "x-real-ip": " 198.51.100.9 " }))).toBe("198.51.100.9");
    expect(clientAddress(h({ "x-forwarded-for": " , " }))).toBe("unknown");
    expect(clientAddress(h({}))).toBe("unknown");
  });
});
