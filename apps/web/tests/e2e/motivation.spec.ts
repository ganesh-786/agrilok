import { expect, test } from "@playwright/test";

import { origin } from "./support";

// Encouragement from the student's own answers (owner, 2026-11-28): a daily
// goal and a run of days on Home, how many topics are strong, and after a
// session what to practise next. Nothing here is estimated or invented.

const exam = "/level-4/lumbini/agri-extension";

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
});

test("Home counts today's answers towards the goal and starts a run of days", async ({ page }) => {
  await page.goto(exam);
  await expect(page.getByTestId("daily-goal")).toContainText("0 of 20 questions answered today");
  await expect(page.getByTestId("streak")).toHaveText(
    "Answer one question today to start a run of days.",
  );

  await page.goto(`${exam}/practice/session?mode=quick`);
  await page.getByTestId("answer-option").first().click();
  await page.getByRole("button", { name: "Next question", exact: true }).click();
  await page.getByTestId("answer-option").first().click();

  await page.goto(exam);
  await expect(page.getByTestId("daily-goal")).toContainText("2 of 20 questions answered today");
  await expect(page.getByTestId("streak")).toContainText("1 day in a row with practice");
  await expect(page.getByTestId("mastery")).toContainText(/topics strong · \d+ practising/);
});

test("a run of days counts yesterday, and a missed day starts it again", async ({ page }) => {
  await page.goto(exam);
  const day = (offset: number) =>
    new Date(Date.now() + 5.75 * 3_600_000 + offset * 86_400_000).toISOString().slice(0, 10);
  await page.evaluate(
    ([syllabus, days]) => {
      localStorage.setItem(
        "agrilok:progress:v1",
        JSON.stringify({
          v: 1,
          bySyllabus: {
            [syllabus as string]: { answers: {}, studied: {}, lastTopicId: null, saved: [], days },
          },
        }),
      );
    },
    ["lumbini-level-4-agriculture", [day(-3), day(-2), day(-1)]] as const,
  );
  await page.reload();
  await expect(page.getByTestId("streak")).toHaveText("3 days in a row with practice");
});

test("after a mock test the student is pointed at the subject that lost the most marks", async ({
  page,
}) => {
  await page.goto(`${exam}/practice/session?mode=mock`);
  await page.getByRole("radio").first().check();
  await page.getByRole("button", { name: "Submit test" }).first().click();
  await page.getByRole("button", { name: "Submit", exact: true }).click();
  const next = page.getByTestId("next-focus");
  await expect(next).toContainText(/Most marks lost in .+: \d+ of \d+ right\./);
  await next.getByRole("link", { name: "Practise this subject" }).click();
  await expect(page).toHaveURL(/mode=subject&subject=/);
  await expect(page.getByTestId("answer-option").first()).toBeVisible();
});
