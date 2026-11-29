import { expect, test, type Page } from "@playwright/test";

import { origin } from "./support";

// Practice answers on one tap (owner, 2026-11-28): tap an option and the page
// says at once whether it is right, why, and where it comes from; then Next.
// A mock test keeps its answers open to change and shows nothing until it is
// submitted, as in the real exam.

const exam = "/level-4/lumbini/agri-extension";

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
});

const options = (page: Page) => page.getByTestId("answer-option");
const verdict = (page: Page) =>
  page.locator("main .feedback-enter").getByText(/^(Correct|Not right)$/);

/** Tap options on fresh sessions until one lands in the wanted state. */
async function answerUntil(page: Page, wanted: "right" | "wrong") {
  for (let attempt = 0; attempt < 4; attempt += 1) {
    await page.goto(`${exam}/practice/session?mode=quick`);
    await options(page).nth(attempt).click();
    await expect(verdict(page)).toBeVisible();
    const state = await options(page).nth(attempt).getAttribute("data-state");
    if (state === wanted) return attempt;
    await page.evaluate(() => {
      localStorage.clear();
      sessionStorage.clear();
    });
  }
  throw new Error(`no option came out ${wanted}`);
}

test("one tap answers: no check step, the verdict and the explanation show at once", async ({
  page,
}) => {
  await page.goto(`${exam}/practice/session?mode=quick`);
  await expect(page.getByRole("button", { name: "Check answer" })).toHaveCount(0);
  await expect(page.getByText("Tap an answer to see if it is right.")).toBeVisible();
  await options(page).first().click();

  await expect(verdict(page)).toBeVisible();
  const feedback = page.locator("main .feedback-enter");
  await expect(feedback.getByText("Explanation", { exact: true })).toBeVisible();
  await expect(feedback.getByText("Source", { exact: true })).toBeVisible();
  // Answered once: the options stop taking taps, and the answer is saved.
  for (const option of await options(page).all()) await expect(option).toBeDisabled();
  const attempts = await page.evaluate(
    () =>
      [...(localStorage.getItem("agrilok:progress:v1") ?? "").matchAll(/"attempts":(\d+)/g)].length,
  );
  expect(attempts).toBe(1);
  await expect(page.getByRole("button", { name: "Next question", exact: true })).toBeVisible();
});

test("a wrong answer shows the right one and why the chosen one is wrong, then Next", async ({
  page,
}) => {
  const tapped = await answerUntil(page, "wrong");
  const feedback = page.locator("main .feedback-enter");
  await expect(verdict(page)).toHaveText("Not right");
  await expect(feedback.getByText(/^Correct answer:/)).toBeVisible();
  await expect(options(page).nth(tapped)).toHaveAttribute("data-state", "wrong");
  await expect(options(page).locator("xpath=self::*[@data-state='right']")).toHaveCount(1);

  const before = await page.locator("form legend.font-display").innerText();
  await page.getByRole("button", { name: "Next question", exact: true }).click();
  await expect(page.locator("form legend.font-display")).not.toHaveText(before);
  await expect(page.locator("main .feedback-enter")).toHaveCount(0);
  await expect(options(page).first()).toBeEnabled();
});

test("a right answer is marked right and says so", async ({ page }) => {
  const tapped = await answerUntil(page, "right");
  await expect(verdict(page)).toHaveText("Correct");
  await expect(options(page).nth(tapped)).toHaveAttribute("data-state", "right");
  await expect(page.locator("main .feedback-enter").getByText(/^Correct answer:/)).toHaveCount(0);
});

test("from the keyboard, Tab moves between options and only Enter answers", async ({ page }) => {
  test.skip(test.info().project.name === "mobile", "A phone has no Tab key.");
  await page.goto(`${exam}/practice/session?mode=quick`);
  await options(page).first().focus();
  await page.keyboard.press("Tab");
  await expect(options(page).nth(1)).toBeFocused();
  // Moving does not answer.
  await expect(page.locator("main .feedback-enter")).toHaveCount(0);
  await page.keyboard.press("Enter");
  await expect(verdict(page)).toBeVisible();
  await expect(page.locator("main .feedback-enter")).toBeFocused();
});

test("a mock test still keeps answers open and shows no verdict until it is submitted", async ({
  page,
}) => {
  await page.goto(`${exam}/practice/session?mode=mock`);
  await expect(options(page)).toHaveCount(0);
  const radios = page.getByRole("radio");
  await radios.first().check();
  await radios.nth(1).check();
  await expect(radios.nth(1)).toBeChecked();
  await expect(page.locator("main .feedback-enter")).toHaveCount(0);
});
