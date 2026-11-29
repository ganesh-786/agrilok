import { describe, expect, it } from "vitest";

import { DAY, HOUR, SignupLimiter, signupLimits } from "@/lib/signup-limit";

const shipped = () => new SignupLimiter(signupLimits(3, 10));

describe("SignupLimiter", () => {
  it("lets one address make three accounts an hour, then says how long to wait", () => {
    const limit = shipped();
    expect([0, 1, 2].map((t) => limit.hit("198.51.100.7", t))).toEqual([null, null, null]);
    expect(limit.hit("198.51.100.7", 10)).toBe(HOUR - 10);
  });

  it("keeps each address's count apart, so one script cannot lock out another student", () => {
    const limit = shipped();
    for (let i = 0; i < 50; i++) limit.hit("203.0.113.9", i);
    expect(limit.hit("198.51.100.7", 60)).toBeNull();
  });

  it("does not count refused attempts, so hammering does not extend the wait", () => {
    const limit = shipped();
    for (let t = 0; t < 3; t++) limit.hit("a", t);
    for (let t = 100; t < 200; t++) limit.hit("a", t);
    expect(limit.hit("a", HOUR + 1)).toBeNull();
  });

  it("caps an address at ten a day even when it spaces them out", () => {
    const limit = shipped();
    const spaced = Array.from({ length: 10 }, (_, i) => limit.hit("a", i * (HOUR + 1)));
    expect(spaced.every((wait) => wait === null)).toBe(true);
    const wait = limit.hit("a", 10 * (HOUR + 1));
    expect(wait).not.toBeNull();
    expect(wait!).toBeGreaterThan(HOUR);
    expect(limit.hit("a", DAY + 1)).toBeNull();
  });

  it("follows the configured figures", () => {
    const limit = new SignupLimiter(signupLimits(1, 5));
    expect(limit.hit("a", 0)).toBeNull();
    expect(limit.hit("a", 1)).toBe(HOUR - 1);
  });
});
