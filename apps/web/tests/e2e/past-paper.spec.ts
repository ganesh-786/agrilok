import { expect, test } from "@playwright/test";

import { origin } from "./support";

// No real paper is published yet (services/evaluation, PUBLISHED). The page says
// so for each level, and shows no question from one.

test.beforeEach(async ({ context }) => {
  await context.addCookies([
    { name: "agrilok_lang", value: "en", url: origin },
    { name: "agrilok_profile", value: "1|level_4|lumbini|agri_extension|", url: origin },
  ]);
});

for (const [name, exam] of [
  ["Level 4", "/level-4/lumbini/agri-extension"],
  ["Level 7", "/level-7/lumbini/agri-extension"],
  ["an exam without a syllabus", "/level-4/koshi/agri-extension"],
] as const) {
  test(`${name} is told plainly that no real paper is offered`, async ({ page }) => {
    await page.goto(`${exam}/practice`);
    await expect(page.getByRole("link", { name: "Practise the real paper" })).toHaveCount(0);
    await page.goto(`${exam}/practice/past-paper`);
    await expect(page.getByTestId("past-question")).toHaveCount(0);
    await expect(page.getByText(/No real Level [47] paper is offered here yet/)).toBeVisible();
  });
}
