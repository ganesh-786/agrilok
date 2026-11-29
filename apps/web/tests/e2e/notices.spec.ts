import { expect, test } from "@playwright/test";

import { origin } from "./support";

// Updates with a commission's real notice board (the API stub serves one for
// Level 7 in Lumbini, tests/fixtures/api-stub.mjs) and without one.

const l7 = "/level-7/lumbini/agri-extension";
const l4 = "/level-4/lumbini/agri-extension";
const l7Koshi = "/level-7/koshi/agri-extension";

test.beforeEach(async ({ context }) => {
  await context.addCookies([
    { name: "agrilok_lang", value: "en", url: origin },
    { name: "agrilok_profile", value: "1|level_7|lumbini|agri_extension|", url: origin },
  ]);
});

test("a read board shows the commission's notices, each opening the commission's own page", async ({
  page,
}) => {
  await page.goto(`${l7}/updates`);
  const board = page.getByRole("region", { name: "Commission notice board" });
  await expect(board).toBeVisible();
  await expect(board).toContainText("Board read");

  const rows = board.getByRole("listitem");
  await expect(rows).toHaveCount(3);
  const first = rows.first().getByRole("link").first();
  await expect(first).toContainText("लिखित परीक्षा कार्यक्रम");
  await expect(first).toContainText("मंसिर ४, २०८३");
  await expect(first).toHaveAttribute("href", "https://ppsc.lumbini.gov.np/notice/9002");
  await expect(first).toHaveAttribute("target", "_blank");
  await expect(first).toHaveAttribute("rel", /noopener/);
  await expect(rows.first().getByRole("link", { name: /^PDF/ })).toHaveAttribute(
    "href",
    "https://ppsc.lumbini.gov.np/media/notices/9002.pdf",
  );
  // The second row has no PDF on the commission's host, so none is offered.
  await expect(rows.nth(1).getByRole("link", { name: /^PDF/ })).toHaveCount(0);
  // A notice for every technical post at the level says so, in words.
  await expect(rows.nth(2)).toContainText("All technical posts");
  await expect(rows.first()).not.toContainText("All technical posts");

  await expect(board.getByRole("link", { name: /Open the full notice board/ })).toHaveAttribute(
    "href",
    "https://ppsc.lumbini.gov.np/notices",
  );
  // Real and example notices never share a page.
  await expect(page.getByText("Example notices")).toHaveCount(0);
  await expect(page.getByText("demo notice")).toHaveCount(0);
});

test("tapping a board notice opens the commission's page in a new tab", async ({
  page,
  context,
}) => {
  // Answer the government address locally: a test never sends a request to a
  // real commission site.
  await context.route("https://ppsc.lumbini.gov.np/**", (route) =>
    route.fulfill({ status: 200, contentType: "text/html", body: "<h1>commission page</h1>" }),
  );
  await page.goto(`${l7}/updates`);
  const link = page
    .getByRole("region", { name: "Commission notice board" })
    .getByRole("link", { name: /^Exams .*लिखित परीक्षा कार्यक्रम/ });
  const [opened] = await Promise.all([context.waitForEvent("page"), link.click()]);
  await opened.waitForLoadState();
  expect(opened.url()).toBe("https://ppsc.lumbini.gov.np/notice/9002");
});

test("the type filter keeps only the kinds the board has", async ({ page }) => {
  await page.goto(`${l7}/updates`);
  const filter = page.getByRole("navigation", { name: "Type" });
  await expect(filter.getByRole("link")).toHaveText(["All", "Exams", "Results"]);
  await filter.getByRole("link", { name: "Results" }).click();
  await expect(page).toHaveURL(new RegExp(`${l7}/updates\\?kind=result$`));
  const rows = page.getByRole("region", { name: "Commission notice board" }).getByRole("listitem");
  await expect(rows).toHaveCount(1);
  await expect(rows.first()).toContainText("नतिजा");
});

test("a level never sees another level's board notices", async ({ page, context }) => {
  await context.addCookies([
    { name: "agrilok_profile", value: "1|level_4|lumbini|agri_extension|", url: origin },
  ]);
  await page.goto(`${l4}/updates`);
  await expect(page.getByText("परीक्षण पङ्क्ति")).toHaveCount(0);
});

test("a commission whose board is not read says so, links to it, and labels examples", async ({
  page,
}) => {
  await page.goto(`${l7Koshi}/updates`);
  const note = page.getByRole("note");
  await expect(note).toContainText("We do not read this commission's notice board yet");
  await expect(note.getByRole("link")).toHaveAttribute("href", "https://psc.koshi.gov.np/");
  await expect(page.getByRole("heading", { name: "Example notices" })).toBeVisible();
});
