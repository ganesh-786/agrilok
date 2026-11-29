import { expect, test, type BrowserContext, type Page } from "@playwright/test";

import { origin } from "./support";

// Mock test history (week 2) and keeping progress with an anonymous account
// (ADR-0017). The runner points the app's Supabase and API at the stand-in in
// tests/fixtures/api-stub.mjs; /__me shows what the "account" holds.

const exam = "/level-4/lumbini/agri-extension";
const stub = process.env.E2E_API_STUB_URL;

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
});

async function finishMock(page: Page) {
  await page.goto(`${exam}/practice/session?mode=mock`);
  await page.locator('input[type="radio"]').first().check();
  await page.getByRole("button", { name: "Submit test" }).first().click();
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Results" })).toBeVisible();
}

type Kept = {
  signups: number;
  progress: Record<string, { level: string; data: { answers: Record<string, unknown> } }>;
  mocks: Record<string, { id: string; level: string }[]>;
};

/** The stand-in account's id for this browser, from its session cookie. */
async function accountOf(context: BrowserContext): Promise<string> {
  const access = (await context.cookies()).find((c) => c.name === "agrilok_sa")?.value ?? "";
  const payload = JSON.parse(Buffer.from(access.split(".")[1] ?? "", "base64url").toString());
  return String(payload.sub);
}

/** What the stand-in holds for one account. Other tests run at the same time with their own. */
async function kept(sub: string) {
  const all = (await (await fetch(`${stub}/__me`)).json()) as Kept;
  return {
    mocks: all.mocks[sub] ?? [],
    progress: Object.entries(all.progress)
      .filter(([key]) => key.startsWith(`${sub}|`))
      .map(([, row]) => row),
  };
}

test("a finished mock test is kept with its score and time, and compared with the last", async ({
  page,
}) => {
  await finishMock(page);
  const compare = page.getByTestId("mock-compare");
  await expect(compare).toContainText("Your first mock test for this exam.");
  await expect(compare).toContainText(/Time taken \d+:\d\d\./);

  await page.goto(`${exam}/practice`);
  const history = page.getByTestId("mock-history");
  await expect(history.locator("li")).toHaveCount(1);
  await expect(history).toContainText(/of \d+ marks · \d+ questions · \d+:\d\d/);

  await finishMock(page);
  await expect(page.getByTestId("mock-compare")).toContainText(
    /of the marks, against -?\d+% last time/,
  );
  await page.goto(`${exam}/practice`);
  await expect(page.getByTestId("mock-history").locator("li")).toHaveCount(2);
});

// Under `next dev` React runs a state updater twice and reports an update made
// while rendering. Saving answers inside the updater did both: the console
// error, and two attempts stored for every answer. A production build shows
// neither, so this test only bites when the runner starts `next dev` (its default).
test("submitting a mock test stores each answer once and updates nothing mid-render", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") errors.push(message.text());
  });
  page.on("pageerror", (error) => errors.push(error.message));

  await page.goto(`${exam}/practice/session?mode=mock`);
  await page.locator('input[type="radio"]').first().check();
  await page.getByRole("button", { name: "Next question", exact: true }).click();
  await page.locator('input[type="radio"]').first().check();
  await page.getByRole("button", { name: "Submit test" }).first().click();
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Results" })).toBeVisible();

  const stored = await page.evaluate(() => {
    const store = JSON.parse(window.localStorage.getItem("agrilok:progress:v1") ?? "{}") as {
      bySyllabus?: Record<
        string,
        { answers: Record<string, { attempts: number }>; mocks?: unknown[] }
      >;
    };
    return Object.values(store.bySyllabus ?? {});
  });
  expect(stored).toHaveLength(1);
  const [record] = stored;
  expect(Object.values(record?.answers ?? {}).map((a) => a.attempts)).toEqual([1, 1]);
  expect(record?.mocks).toHaveLength(1);
  expect(errors.filter((e) => /Cannot update a component|while rendering/.test(e))).toEqual([]);
});

test("Level 7 never shows a Level 4 mock test", async ({ page }) => {
  await finishMock(page);
  await page.goto("/level-7/lumbini/agri-extension/practice");
  const panel = page.locator("#mock-history").locator("xpath=ancestor::section[1]");
  if ((await page.locator("#mock-history").count()) > 0) {
    await expect(panel).toContainText("Mock tests you finish show up here");
    await expect(page.getByTestId("mock-history")).toHaveCount(0);
  }
});

test.describe("keeping progress", () => {
  test.skip(!stub, "Needs the stand-in for Supabase and the API.");

  test("turning it on copies answers and mock tests, and deleting removes only the copy", async ({
    page,
    context,
  }) => {
    await page.goto(`${exam}/practice`);
    const keep = page.locator("section").filter({ has: page.locator("#keep") });
    await expect(keep).toContainText("saved in this browser only");
    await keep.getByRole("button", { name: "Keep my progress" }).click();
    await expect(keep.getByRole("status")).toContainText("kept with an anonymous account");

    // The session is the server's: never readable by page script, sent only to /api/me.
    const cookies = (await context.cookies()).filter((c) => c.name.startsWith("agrilok_s"));
    expect(cookies.map((c) => [c.name, c.httpOnly, c.path, c.sameSite]).sort()).toEqual([
      ["agrilok_sa", true, "/api/me", "Lax"],
      ["agrilok_sr", true, "/api/me", "Lax"],
    ]);
    expect(await page.evaluate(() => document.cookie)).not.toContain("agrilok_s");

    const sub = await accountOf(context);
    await finishMock(page);
    await expect
      .poll(async () => (await kept(sub)).mocks.length, { timeout: 20_000 })
      .toBeGreaterThan(0);
    await expect
      .poll(
        async () =>
          (await kept(sub)).progress.some(
            (row) => row.level === "level_4" && Object.keys(row.data.answers).length > 0,
          ),
        { timeout: 20_000 },
      )
      .toBe(true);

    await page.goto(`${exam}/practice`);
    await keep.getByRole("button", { name: "Delete the kept copy" }).click();
    await expect(keep).toContainText("Your progress in this browser stays");
    await keep.getByRole("button", { name: "Delete it", exact: true }).click();
    await expect(keep).toContainText("saved in this browser only");

    const after = await kept(sub);
    expect(after.mocks).toHaveLength(0);
    expect(after.progress).toHaveLength(0);
    // The device's own history is the student's, and stays.
    await expect(page.getByTestId("mock-history").locator("li")).toHaveCount(1);
  });

  test("a browser that lost its stored progress gets it back from the account", async ({
    page,
    context,
  }) => {
    await page.goto(`${exam}/practice`);
    const keep = page.locator("section").filter({ has: page.locator("#keep") });
    await keep.getByRole("button", { name: "Keep my progress" }).click();
    await expect(keep.getByRole("status")).toBeVisible();
    const sub = await accountOf(context);
    await finishMock(page);
    await expect
      .poll(async () => (await kept(sub)).mocks.length, { timeout: 20_000 })
      .toBeGreaterThan(0);

    // What a browser that clears script storage by itself does: the page's
    // storage goes, the server's cookie stays.
    await page.evaluate(() => window.localStorage.clear());
    await page.goto(`${exam}/practice`);
    await expect(page.getByTestId("mock-history").locator("li")).toHaveCount(1, {
      timeout: 15_000,
    });
  });

  test("a save that arrives after the delete leaves nothing behind", async ({
    page,
    context,
    playwright,
  }) => {
    await page.goto(`${exam}/practice`);
    const keep = page.locator("section").filter({ has: page.locator("#keep") });
    await keep.getByRole("button", { name: "Keep my progress" }).click();
    await expect(keep.getByRole("status")).toContainText("kept with an anonymous account");
    const sub = await accountOf(context);
    // What a save already on its way carries: this session's cookies, still valid.
    const cookie = (await context.cookies())
      .filter((c) => c.name.startsWith("agrilok_s"))
      .map((c) => `${c.name}=${c.value}`)
      .join("; ");

    await keep.getByRole("button", { name: "Delete the kept copy" }).click();
    await keep.getByRole("button", { name: "Delete it", exact: true }).click();
    await expect(keep).toContainText("saved in this browser only");

    const late = await playwright.request.newContext();
    const response = await late.put(
      `${origin}/api/me/level-4/lumbini-level-4-agriculture/progress`,
      { headers: { origin, cookie }, data: { answers: {} } },
    );
    expect(response.status()).toBe(401);
    // The stale session is dropped, so no page goes on saying "kept".
    expect(response.headers()["set-cookie"]).toContain("agrilok_sr=;");
    await late.dispose();
    expect((await kept(sub)).progress).toHaveLength(0);
  });

  test("the account routes refuse a request made from another site", async ({ request }) => {
    for (const method of ["post", "delete"] as const) {
      const response = await request[method](`${origin}/api/me`, {
        headers: { origin: "https://evil.example" },
      });
      expect(response.status(), method).toBe(403);
    }
    const put = await request.put(`${origin}/api/me/level-4/lumbini-level-4-agriculture/progress`, {
      headers: { origin: "https://evil.example", "content-type": "application/json" },
      data: { answers: {} },
    });
    expect(put.status()).toBe(403);
  });

  test("a script that forges the Origin gets a few accounts per address, not the shared limit", async ({
    playwright,
  }, testInfo) => {
    // The probe of 2026-11-28: a script sets Origin to match the host, keeps
    // no cookies, and signs up again and again, using up the sign-up limit
    // Supabase applies to this server's one address.
    const limit = Number(process.env.E2E_SIGNUP_LIMIT_PER_HOUR);
    expect(limit).toBeGreaterThan(0);
    // One address per device project and per attempt, so neither the two
    // projects nor a retry ever share a count.
    const address = `e2e-${testInfo.project.name}-${testInfo.retry}-${Date.now()}`;
    const signUp = async (from: string) => {
      // A fresh context each time: no cookie, so every request asks for a new account.
      const fresh = await playwright.request.newContext();
      try {
        return await fresh.post(`${origin}/api/me`, {
          headers: { origin, "x-forwarded-for": from },
        });
      } finally {
        await fresh.dispose();
      }
    };
    for (let i = 0; i < limit; i++)
      expect((await signUp(address)).status(), `sign-up ${i}`).toBe(200);
    const refused = await signUp(address);
    expect(refused.status()).toBe(429);
    expect(Number(refused.headers()["retry-after"])).toBeGreaterThan(0);
    // Another student is still let in.
    expect((await signUp(`${address}-other`)).status()).toBe(200);
  });

  test("an address outside the two levels or the id alphabet is not an account route", async ({
    request,
  }) => {
    for (const path of [
      "/api/me/level-9/x/progress",
      "/api/me/level-4/a%00b/progress",
      "/api/me/level-4/..%2F..%2Fetc/mocks",
    ]) {
      expect((await request.get(`${origin}${path}`)).status(), path).toBe(404);
    }
  });
});
