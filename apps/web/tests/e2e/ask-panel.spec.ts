import { expect, test, type Locator, type Page } from "@playwright/test";

import { QUESTIONS, origin } from "./support";

// Ask is a button in the bottom right corner of every study page and a panel
// that opens from it (ADR-0015). A panel is working only when it opens, takes
// the focus, answers, gives the focus back and gets out of the way: none of
// that can be read off the markup, so each is done here in a browser.
//
// The answer service is a stand-in (tests/fixtures/api-stub.mjs).

const l4 = "/level-4/lumbini/agri-extension";
const l7 = "/level-7/lumbini/agri-extension";
const unsupported = "/level-4/karnali/fisheries";

test.beforeEach(async ({ context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "en", url: origin }]);
});

const mobile = () => test.info().project.name === "mobile";
const launcher = (page: Page) => page.getByTestId("ask-launcher");
const panel = (page: Page) => page.getByTestId("ask-panel");
const field = (page: Page) => panel(page).getByRole("textbox", { name: "Your question" });

async function openPanel(page: Page) {
  // The button is a link until the page's script has run.
  await expect(launcher(page)).toHaveAttribute("aria-haspopup", "dialog");
  await launcher(page).click();
  await expect(panel(page)).toBeVisible();
}

async function askInPanel(page: Page, question: string) {
  await field(page).fill(question);
  await panel(page).getByRole("button", { name: "Ask", exact: true }).click();
}

async function box(locator: Locator) {
  const found = await locator.boundingBox();
  expect(found, "the element has no box: it is not drawn").not.toBeNull();
  return found!;
}

function overlap(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
) {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** Whether the element is what is painted at its own centre. */
async function onTop(locator: Locator) {
  return locator.evaluate((element) => {
    const rect = element.getBoundingClientRect();
    const hit = document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2);
    return element.contains(hit);
  });
}

test("the Ask button is on every study page, in the corner, clear of the navigation", async ({
  page,
}) => {
  // Eight pages, each waited on until the network is quiet.
  test.slow();
  for (const path of [
    l4,
    `${l4}/syllabus`,
    `${l4}/syllabus/u5-5.3`,
    `${l4}/practice`,
    `${l4}/updates`,
    `${l4}/guide`,
    unsupported,
    // An exam with no syllabus has no conversation on its Ask page, so the button stays.
    `${unsupported}/ask`,
  ]) {
    await page.goto(path);
    await page.waitForLoadState("networkidle");
    const button = launcher(page);
    await expect(button, path).toBeVisible();
    await expect(button).toHaveAccessibleName("Ask a question");
    const at = await box(button);
    const view = page.viewportSize()!;
    // Large enough to press, and in the right-hand corner.
    expect(at.width, path).toBeGreaterThanOrEqual(44);
    expect(at.height, path).toBeGreaterThanOrEqual(44);
    expect(view.width - (at.x + at.width), path).toBeLessThanOrEqual(32);
    expect(at.y + at.height, path).toBeLessThanOrEqual(view.height);
    // Nothing is drawn over it, and it is drawn over no part of the navigation.
    expect(await onTop(button), `${path}: the button is covered`).toBe(true);
    if (mobile()) {
      const nav = await box(page.getByTestId("bottom-nav"));
      expect(overlap(at, nav), `${path}: the button covers the bottom navigation`).toBe(false);
    }
  }
});

test("the Ask page is the conversation itself, so it has no button and no panel", async ({
  page,
}) => {
  await page.goto(`${l4}/ask`);
  await page.waitForLoadState("networkidle");

  await expect(page.locator("main h1")).toHaveText("Ask");
  await expect(launcher(page)).toBeHidden();
  await expect(page.getByTestId("ask-chat")).toHaveCount(1);
  await expect(page.getByTestId("ask-chat")).toHaveAttribute("data-variant", "page");
});

test("opening puts the focus on the question, and Escape gives it back", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  await expect(page.getByRole("dialog", { name: "Ask agrilok", exact: true })).toBeVisible();
  await expect(field(page)).toBeFocused();
  // The button is not left behind the panel it opened.
  await expect(launcher(page)).toBeHidden();
  // What it does and does not do is said before anything is asked.
  await expect(panel(page).getByTestId("ask-intro")).toContainText(
    "Nobody here has checked those pages",
  );
  await expect(panel(page)).toContainText("Do not type your name, phone number or email");

  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
  await expect(launcher(page)).toBeVisible();
  await expect(launcher(page)).toBeFocused();

  // The close button does the same.
  await launcher(page).click();
  await expect(field(page)).toBeFocused();
  await panel(page).getByRole("button", { name: "Close", exact: true }).click();
  await expect(panel(page)).toBeHidden();
  await expect(launcher(page)).toBeFocused();
});

test("it opens from the keyboard", async ({ page }) => {
  test.skip(mobile(), "A phone has no Tab key.");
  await page.goto(l4);
  await expect(launcher(page)).toHaveAttribute("aria-haspopup", "dialog");

  await launcher(page).focus();
  await page.keyboard.press("Enter");

  await expect(panel(page)).toBeVisible();
  await expect(field(page)).toBeFocused();
});

test("on a laptop it is a window in the corner and the page behind stays usable", async ({
  page,
}) => {
  test.skip(mobile(), "On a phone the panel is the whole screen.");
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  expect(await panel(page).evaluate((dialog) => dialog.matches(":modal"))).toBe(false);
  const at = await box(panel(page));
  const view = page.viewportSize()!;
  expect(at.width).toBeLessThanOrEqual(480);
  expect(view.width - (at.x + at.width)).toBeLessThanOrEqual(32);
  expect(view.height - (at.y + at.height)).toBeLessThanOrEqual(32);
  expect(at.y).toBeGreaterThanOrEqual(0);

  // A link on the page still works, and the window stays open on the page it leads to.
  await page.getByTestId("top-nav").getByRole("link", { name: "Practice", exact: true }).click();
  await expect(page).toHaveURL(`${origin}${l4}/practice`);
  await expect(page.locator("main h1")).toHaveText("Practice");
  await expect(panel(page)).toBeVisible();

  // Escape closes it even when the focus is somewhere on the page behind it,
  // so it can never keep a focused control hidden underneath.
  await page.getByTestId("top-nav").getByRole("link", { name: "Syllabus", exact: true }).focus();
  await page.keyboard.press("Escape");
  await expect(panel(page)).toBeHidden();
});

test("on a phone it is the whole screen and nothing behind it can be reached", async ({ page }) => {
  test.skip(!mobile(), "From a tablet up the panel is a window in the corner.");
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  expect(await panel(page).evaluate((dialog) => dialog.matches(":modal"))).toBe(true);
  const view = page.viewportSize()!;
  // Once it has finished rising into place.
  await expect
    .poll(async () => {
      const at = await box(panel(page));
      return [at.x, at.y, at.width, at.height].map(Math.round);
    })
    .toEqual([0, 0, view.width, view.height]);
  // The bottom navigation is behind it and cannot take a tap.
  const home = page.getByTestId("bottom-nav").getByRole("link", { name: "Home", exact: true });
  expect(await onTop(home)).toBe(false);

  // The header's controls are large enough to press.
  for (const name of ["Close", "Open the full Ask page"]) {
    const control = await box(
      panel(page).getByRole(name === "Close" ? "button" : "link", { name }),
    );
    expect(control.width, name).toBeGreaterThanOrEqual(44);
    expect(control.height, name).toBeGreaterThanOrEqual(44);
  }

  // A link inside it that leads to another page does not leave the panel in front of that page.
  await panel(page).getByRole("link", { name: "Open the full Ask page" }).click();
  await expect(page).toHaveURL(`${origin}${l4}/ask`);
  await expect(panel(page)).toBeHidden();
  await expect(page.locator("main h1")).toHaveText("Ask");
});

test("on a phone a link in a reply closes the panel on the page it opens", async ({ page }) => {
  test.skip(!mobile(), "From a tablet up the window stays open beside the page.");
  await page.goto(`${l4}/practice`);
  await openPanel(page);
  // The stand-in service does not know this one, so the demo notes reply,
  // with a link to another study page.
  await askInPanel(page, "What is the capital of France?");
  const link = panel(page).getByRole("link", { name: "Search the syllabus", exact: true });
  await expect(link).toBeVisible();

  await link.click();

  await expect(page).toHaveURL(`${origin}${l4}/syllabus`);
  await expect(page.locator("main h1")).toHaveText("Syllabus");
  // The page it opened is not left behind a full-screen panel, and can be used.
  await expect(panel(page)).toBeHidden();
  await expect(launcher(page)).toBeVisible();
  const home = page.getByTestId("bottom-nav").getByRole("link", { name: "Home", exact: true });
  expect(await onTop(home)).toBe(true);
  // The conversation is still there when the panel is opened again.
  await launcher(page).click();
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
});

test("a question shows at once, then the reply, and the box is ready for the next", async ({
  page,
}) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  await askInPanel(page, QUESTIONS.slow);
  // While the service is working: the question, and what is being done.
  const pending = panel(page).getByTestId("ask-pending");
  await expect(pending).toContainText(QUESTIONS.slow);
  await expect(pending.getByRole("status")).toHaveText("Searching the library and the web…");
  await expect(field(page)).toHaveValue("");
  await expect(panel(page).getByRole("button", { name: "Finding the answer…" })).toBeDisabled();

  const turns = panel(page).getByTestId("ask-turn");
  await expect(turns).toHaveCount(1);
  await expect(pending).toHaveCount(0);
  await expect(turns.first().getByTestId("ask-question")).toContainText(QUESTIONS.slow);
  await expect(turns.first().getByTestId("not-answered")).toBeVisible();
  // The conversation is a log a screen reader hears new replies from.
  await expect(panel(page).getByRole("log", { name: "Conversation", exact: true })).toBeVisible();

  // A second question goes under the first.
  await askInPanel(page, QUESTIONS.library);
  await expect(turns).toHaveCount(2);
  await expect(turns.nth(1).getByText("From the library", { exact: true })).toBeVisible();
  await expect(turns.nth(1).getByTestId("library-answer")).toBeVisible();
  // Two answers on one page, and every citation marker still leads to its own source.
  const ids = await panel(page)
    .locator("[id]")
    .evaluateAll((all) => all.map((el) => el.id));
  expect(new Set(ids).size, "ids repeat inside the panel").toBe(ids.length);
});

test("web pages fit the panel, and the newest reply is brought into view", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await askInPanel(page, QUESTIONS.library);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
  await askInPanel(page, QUESTIONS.web);

  const results = panel(page).getByTestId("web-results");
  await expect(results).toBeVisible();
  await expect(results.getByTestId("web-page")).toHaveCount(4);
  await expect(results.getByTestId("web-match").first()).toHaveText("Match: High · 82%");

  const scroller = panel(page).getByTestId("ask-log-scroller");
  // Nothing in the list is wider than the panel, and the page did not grow sideways either.
  expect(await scroller.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(1);
  // The question just asked is inside the visible part of the list.
  const question = await box(panel(page).getByTestId("ask-question").nth(1));
  const view = await box(scroller);
  expect(question.y).toBeGreaterThanOrEqual(view.y - 1);
  expect(question.y).toBeLessThan(view.y + view.height);
});

test("the conversation survives a reload and is the same one on the Ask page", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await askInPanel(page, QUESTIONS.library);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);

  await page.reload();
  await openPanel(page);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
  await expect(panel(page).getByTestId("ask-question")).toContainText(QUESTIONS.library);
  await expect(panel(page)).toContainText("This conversation stays in this tab only");

  await page.goto(`${l4}/ask`);
  const onPage = page.locator("main").getByTestId("ask-turn");
  await expect(onPage).toHaveCount(1);
  await expect(onPage.getByTestId("library-answer")).toBeVisible();
});

test("a conversation belongs to one exam and is never shown under another", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await askInPanel(page, QUESTIONS.library);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
  await page.keyboard.press("Escape");

  await page.goto(`${l7}/syllabus`);
  await openPanel(page);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
  await expect(panel(page).getByTestId("ask-intro")).toBeVisible();

  // And a question asked here is asked of this exam.
  await askInPanel(page, QUESTIONS.library);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);
});

test("clearing empties the conversation for good", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await askInPanel(page, QUESTIONS.web);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(1);

  await panel(page).getByRole("button", { name: "Clear conversation", exact: true }).click();
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
  await expect(panel(page).getByTestId("ask-intro")).toBeVisible();
  await expect(field(page)).toBeFocused();

  await page.reload();
  await openPanel(page);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
  expect(
    await page.evaluate(() =>
      Object.keys(sessionStorage).filter((key) => key.startsWith("agrilok:ask-conversation")),
    ),
  ).toEqual([]);
});

test("a stored conversation of the wrong shape is dropped, not drawn", async ({ page }) => {
  await page.addInitScript((path) => {
    sessionStorage.setItem(
      `agrilok:ask-conversation:v1:${path}`,
      JSON.stringify([
        { id: "a", turn: { via: "api", result: { question: "No arrays", status: "answered" } } },
        { id: "b", turn: { via: "nobody", result: { question: "Unknown sender" } } },
        "not a turn",
      ]),
    );
  }, l4);
  const problems: string[] = [];
  page.on("pageerror", (error) => problems.push(String(error)));

  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
  await expect(panel(page).getByTestId("ask-intro")).toBeVisible();
  expect(problems).toEqual([]);
});

test("something to fix is said beside the box, with the question left in it", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);

  await askInPanel(page, "My phone is 9841234567, what is soil?");

  await expect(panel(page).getByTestId("ask-error")).toContainText("phone number or email");
  await expect(field(page)).toHaveValue("My phone is 9841234567, what is soil?");
  await expect(field(page)).toBeFocused();
  await expect(field(page)).toHaveAttribute("aria-invalid", "true");
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
});

test("a stopped question in the panel is offered no search anywhere", async ({ page }) => {
  await page.goto(`${l4}/syllabus`);
  await openPanel(page);
  await askInPanel(page, QUESTIONS.stopped);

  await expect(panel(page).getByTestId("web-stopped")).toHaveAttribute("data-reason", "weapons");
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
});

test("the button and a passing message do not sit on each other", async ({ page }) => {
  // A change of exam is confirmed by a toast, in the same corner as the button.
  await page.goto(`${l4}/updates?switched=1`);
  const toast = page.getByTestId("toast");
  await expect(toast).toBeVisible();
  await expect(launcher(page)).toBeVisible();

  expect(overlap(await box(toast), await box(launcher(page)))).toBe(false);
});

for (const theme of ["light", "dark"] as const) {
  test(`the panel reads in Nepali, in the ${theme} theme`, async ({ page, context }) => {
    await context.addCookies([{ name: "agrilok_lang", value: "ne", url: origin }]);
    await page.addInitScript((value) => localStorage.setItem("agrilok:theme", value), theme);
    await page.goto(`${l4}/syllabus`);
    await expect(page.locator("html")).toHaveAttribute("data-theme", theme);

    await expect(launcher(page)).toHaveAccessibleName("प्रश्न सोध्नुहोस्");
    await expect(launcher(page)).toHaveAttribute("aria-haspopup", "dialog");
    await launcher(page).click();
    await expect(
      page.getByRole("dialog", { name: "agrilok लाई सोध्नुहोस्", exact: true }),
    ).toBeVisible();
    const question = panel(page).getByRole("textbox", { name: "तपाईंको प्रश्न" });
    await question.fill(QUESTIONS.web);
    await panel(page).getByRole("button", { name: "सोध्नुहोस्", exact: true }).click();

    const results = panel(page).getByTestId("web-results");
    await expect(results.getByText("वेब खोज", { exact: true })).toBeVisible();
    await expect(results.getByTestId("web-match").first()).toHaveText("मिलान: उच्च · ८२%");
    // No Nepali label is cut off: nothing in the list is wider than the panel.
    const scroller = panel(page).getByTestId("ask-log-scroller");
    expect(await scroller.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  });
}

test.describe("with JavaScript switched off", () => {
  test.use({ javaScriptEnabled: false });

  test("the button is a plain link to the Ask page, where the form posts", async ({ page }) => {
    await page.goto(`${l4}/syllabus`);

    const link = launcher(page);
    await expect(link).toBeVisible();
    await expect(link).toHaveAttribute("href", `${l4}/ask`);
    await expect(panel(page)).toBeHidden();
    if (mobile()) {
      // Script measures the bottom navigation. Without it the two still must not overlap.
      expect(overlap(await box(link), await box(page.getByTestId("bottom-nav")))).toBe(false);
    }

    await link.click();
    await expect(page).toHaveURL(`${origin}${l4}/ask`);
    await page.getByRole("textbox", { name: "Your question", exact: true }).fill(QUESTIONS.library);
    await page.getByRole("button", { name: "Ask", exact: true }).click();
    await expect(page.getByTestId("library-answer")).toBeVisible();
    await expect(page.getByText("From the library", { exact: true })).toBeVisible();
  });
});

// Reported 2026-11-28: after a few answers the close button was gone until the
// conversation was cleared. Screen-reader-only labels inside the replies are
// absolutely positioned; they escaped the conversation's scroller, made the
// panel itself scrollable, and anything that brought one into view (a tap on a
// link in an answer, a screen reader) scrolled the header off the top.
test("the close button stays in view however long the conversation gets", async ({ page }) => {
  await page.goto(l4);
  await openPanel(page);
  for (const question of [QUESTIONS.library, QUESTIONS.web, QUESTIONS.none, QUESTIONS.library]) {
    await askInPanel(page, question);
    await expect(panel(page).getByTestId("ask-reply").last()).toBeVisible();
  }
  const close = panel(page).getByTestId("ask-close");
  await page.evaluate(() => {
    const deep = document.querySelectorAll<HTMLElement>(
      "[data-testid=ask-log-scroller] .sr-only, [data-testid=ask-log-scroller] a",
    );
    for (const element of deep) element.scrollIntoView();
    deep[0]?.focus();
  });
  const measured = await panel(page).evaluate((dialog) => ({
    scrolled: dialog.scrollTop,
    overflow: dialog.scrollHeight - dialog.clientHeight,
  }));
  expect(measured.scrolled, "the panel itself scrolled").toBe(0);
  expect(measured.overflow, "the panel holds more than it shows").toBeLessThanOrEqual(1);
  expect(await onTop(close)).toBe(true);
  await close.click();
  await expect(panel(page)).toBeHidden();
});

test("a deployed site says to try again when the service is down, and keeps the question", async ({
  page,
}) => {
  test.skip(process.env.E2E_DEMO_ANSWERS !== "0", "Run with E2E_DEMO_ANSWERS=0.");
  await page.goto(`${l4}/practice`);
  await openPanel(page);
  // The stand-in does not know this one and answers 503.
  const question = "What is the capital of France?";
  const field = panel(page).getByRole("textbox");
  await field.fill(question);
  await panel(page).getByRole("button", { name: "Ask", exact: true }).click();
  await expect(panel(page).getByTestId("ask-error")).toContainText("try again in a minute");
  await expect(field).toHaveValue(question);
  await expect(panel(page).getByTestId("ask-turn")).toHaveCount(0);
  // A prototype switch left in a cookie cannot bring the demo notes back.
  await page.context().addCookies([{ name: "agrilok_sim", value: "ai", url: origin }]);
  await panel(page).getByRole("button", { name: "Ask", exact: true }).click();
  await expect(panel(page).getByTestId("ask-error")).toContainText("try again in a minute");
  await expect(panel(page).getByTestId("demo-paused")).toHaveCount(0);
});
