import { describe, expect, it } from "vitest";

import { demoAnswersAllowed } from "@/lib/demo-answers";

describe("demoAnswersAllowed", () => {
  it("is off in production unless it is turned on on purpose", () => {
    expect(demoAnswersAllowed(undefined, "production")).toBe(false);
    expect(demoAnswersAllowed("", "production")).toBe(false);
    expect(demoAnswersAllowed("true", "production")).toBe(false);
    expect(demoAnswersAllowed("1", "production")).toBe(true);
  });

  it("is on in development unless it is turned off", () => {
    expect(demoAnswersAllowed(undefined, "development")).toBe(true);
    expect(demoAnswersAllowed("0", "development")).toBe(false);
  });
});
