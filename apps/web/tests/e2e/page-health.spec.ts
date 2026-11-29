import { expect, test } from "@playwright/test";

import { origin } from "./support";

// A page that renders with an error in the console is not finished, even if
// it looks right: an invalid nesting or a hydration mismatch means the server
// and the browser disagree about the page. This once hid a report form nested
// inside the answer form, where sending a report also re-submitted the answer.

const exam = "/level-4/lumbini/agri-extension";
const routes = [
  exam,
  `${exam}/syllabus`,
  `${exam}/syllabus/u5-5.3`,
  `${exam}/practice`,
  `${exam}/practice/review`,
  `${exam}/updates`,
  `${exam}/updates/l4-exam-schedule`,
  `${exam}/guide`,
  `${exam}/ask`,
  "/level-4/karnali/fisheries",
  "/level-4/karnali/fisheries/guide",
  "/start",
  "/how-it-works",
  "/privacy",
  "/credits",
];

test("study and public pages load without console errors", async ({ page, context }) => {
  test.setTimeout(90_000);
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(`${page.url()}: ${message.text().slice(0, 300)}`);
  });
  page.on("pageerror", (error) => problems.push(`${page.url()}: ${String(error).slice(0, 300)}`));
  for (const route of routes) {
    await page.goto(route);
    await expect(page.locator("main h1")).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(problems).toEqual([]);
});

test("a practice answer and its report form are separate forms", async ({ page, context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
  const problems: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") problems.push(message.text().slice(0, 300));
  });
  await page.goto(`${exam}/practice/session?mode=quick`);
  await page.getByTestId("answer-option").first().click();
  await expect(page.locator("main .feedback-enter")).toBeVisible();
  expect(await page.locator("form form").count()).toBe(0);

  // Sending a report must not submit the answer a second time.
  const attempts = () =>
    page.evaluate(() => {
      const stored = Object.keys(localStorage)
        .filter((key) => key.startsWith("agrilok:"))
        .map((key) => localStorage.getItem(key) ?? "")
        .join("");
      return [...stored.matchAll(/"attempts":(\d+)/g)].reduce((sum, m) => sum + Number(m[1]), 0);
    });
  const before = await attempts();
  expect(before).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Report a problem", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("radio").first().check();
  await dialog.getByRole("button", { name: "Send", exact: true }).click();
  await expect(dialog.getByRole("status")).toBeVisible();
  expect(await attempts()).toBe(before);
  expect(problems).toEqual([]);
});

// A cut share link or a pasted Devanagari address can lose part of its
// percent-encoding. Next.js has already decoded search params, so decoding the
// topic a second time threw a URIError and a 500 page (probe, 2026-11-28).
test("a malformed address is a usable page or a not-found page, never a server error", async ({
  page,
}) => {
  for (const route of [`${exam}/ask?topic=%25`, `${exam}/ask?topic=%25E0%25A4`]) {
    const response = await page.goto(route);
    expect(response?.status(), route).toBe(200);
    await expect(page.locator("main h1")).toBeVisible();
  }
  // A segment holding an escaped "%" is decoded once and is simply not found.
  // (An escape that is not valid UTF-8, such as %E0%A4, never reaches the app:
  // Next.js 16.4 answers 500 itself, on any path, before routing.)
  for (const route of [
    `${exam}/syllabus/%25`,
    `${exam}/practice/question/%25zz`,
    `${exam}/updates/%2525`,
  ]) {
    const response = await page.goto(route);
    expect(response?.status(), route).toBe(404);
  }
});

test("a production server sends the security headers, HSTS included", async ({ request }) => {
  // HSTS is sent only by a production build, so this needs E2E_SERVER=start.
  test.skip(process.env.E2E_SERVER !== "start", "HSTS is not sent by the development server");
  const response = await request.get(`${origin}/start`);
  const headers = response.headers();
  expect(headers["strict-transport-security"]).toBe("max-age=63072000; includeSubDomains");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["content-security-policy"]).toContain("nonce-");
});
