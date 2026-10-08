import { expect, test, type Page } from "@playwright/test";

// What a student is offered when Ask does not answer: a search of government
// sites, opened by them. The link is checked, never followed: these tests must
// not send anything to a search engine.

const origin = "http://127.0.0.1:3000";
const exam = "/level-4/lumbini/agri-extension";
const outsideTheLibrary = "What is the capital of France?";

async function ask(page: Page, question: string, labels = { field: "Your question", send: "Ask" }) {
  await page.goto(`${exam}/ask`);
  await page.getByRole("textbox", { name: labels.field, exact: true }).fill(question);
  await page.getByRole("button", { name: labels.send, exact: true }).click();
}

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
});

test("a question the library cannot answer offers a search of government sites", async ({
  page,
}) => {
  await ask(page, outsideTheLibrary);

  await expect(page.getByText("Not in the library", { exact: true })).toBeVisible();
  const block = page.getByTestId("official-search");
  await expect(block.getByRole("heading", { name: "Government sites", exact: true })).toBeVisible();
  const link = block.getByRole("link", { name: /^Search for this question/ });
  await expect(link).toHaveAttribute(
    "href",
    "https://www.google.com/search?q=site%3Agov.np%20What%20is%20the%20capital%20of%20France%3F",
  );
  // A new tab, with nothing about this page passed on.
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  await expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
  // The student is told where the question goes before they send it.
  await expect(block).toContainText("sends it your question");
  await expect(block).toContainText("agrilok has not checked the results");
  // The syllabus search stays the first thing offered.
  await expect(page.getByRole("link", { name: "Search the syllabus", exact: true })).toBeVisible();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true);
});

test("an answered question shows its sources and no search", async ({ page }) => {
  await ask(page, "How many marks does a wrong answer lose?");

  await expect(page.locator("#answer-title")).toBeVisible();
  await expect(page.getByTestId("official-search")).toHaveCount(0);
});

test("a question with personal details is never offered to a search engine", async ({ page }) => {
  await ask(page, "My phone is 9841234567, what is soil?");

  await expect(page.locator("#ask-error")).toContainText("phone number or email");
  await expect(page.getByTestId("official-search")).toHaveCount(0);
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
});

test("the search is still offered while new answers are paused", async ({ page, context }) => {
  await context.addCookies([{ name: "agrilok_sim", value: "ai", url: origin }]);

  await ask(page, outsideTheLibrary);

  await expect(page.getByText("New answers are paused", { exact: true })).toBeVisible();
  await expect(
    page.getByTestId("official-search").getByRole("link", { name: /^Search for this question/ }),
  ).toBeVisible();
});

test("a Nepali reader gets the search in Nepali, for the Nepali question", async ({
  page,
  context,
}) => {
  await context.addCookies([{ name: "agrilok_lang", value: "ne", url: origin }]);
  const question = "फ्रान्सको राजधानी के हो?";

  await ask(page, question, { field: "तपाईंको प्रश्न", send: "सोध्नुहोस्" });

  const block = page.getByTestId("official-search");
  await expect(block.getByRole("heading", { name: "सरकारी साइट", exact: true })).toBeVisible();
  const href = await block
    .getByRole("link", { name: /^यो प्रश्न खोज्नुहोस्/ })
    .getAttribute("href");
  expect(new URL(href ?? "").host).toBe("www.google.com");
  expect(new URL(href ?? "").searchParams.get("q")).toBe(`site:gov.np ${question}`);
});
