import { describe, expect, it } from "vitest";

import { showDemoBanner } from "./demo-banner";

describe("showDemoBanner", () => {
  it("is on for a public address when nothing is set", () => {
    expect(showDemoBanner(undefined, "agrilok.example.org")).toBe(true);
    expect(showDemoBanner(undefined, "agrilok.vercel.app")).toBe(true);
    expect(showDemoBanner("", "203.0.113.9:443")).toBe(true);
  });

  it("is off on a developer's own machine and network", () => {
    for (const host of [
      "localhost:3000",
      "127.0.0.1:3100",
      "[::1]:3000",
      "192.168.1.67:3000",
      "10.0.0.5",
      "172.20.1.2:8080",
      "laptop.local",
    ]) {
      expect(showDemoBanner(undefined, host), host).toBe(false);
    }
  });

  it("an explicit setting wins either way", () => {
    expect(showDemoBanner("1", "localhost:3000")).toBe(true);
    expect(showDemoBanner("0", "agrilok.example.org")).toBe(false);
  });

  it("an address that only looks local is still public", () => {
    expect(showDemoBanner(undefined, "localhost.evil.example")).toBe(true);
    expect(showDemoBanner(undefined, "172.32.0.1")).toBe(true);
    expect(showDemoBanner(undefined, "192.169.1.1")).toBe(true);
  });

  it("with no host it shows, rather than risk hiding it", () => {
    expect(showDemoBanner(undefined, null)).toBe(true);
  });
});
