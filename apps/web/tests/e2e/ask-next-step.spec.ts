import { expect, test, type Page } from "@playwright/test";

import { QUESTIONS, askedOfService, origin } from "./support";

// What a student gets when the library does not answer (ADR-0014, ADR-0015):
// web pages to read, a plain statement that the web was not searched, or the
// link that opens a search. No link is ever followed here: these tests must
// not send anything to a search engine.
//
// The answer service is a stand-in (tests/fixtures/api-stub.mjs), started by
// the runner. It knows the QUESTIONS and is "down" for every other question,
// which is how the demo fallback is reached.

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

test("web pages are shown as a tagged list, each with its kind and its match", async ({ page }) => {
  await ask(page, QUESTIONS.web);

  // Still a refusal: the library did not answer, and nothing was written from the web.
  await expect(page.getByTestId("not-answered")).toContainText("Not answered");
  await expect(page.getByTestId("library-answer")).toHaveCount(0);

  const results = page.getByTestId("web-results");
  await expect(results.getByText("Web search", { exact: true })).toBeVisible();
  await expect(results.getByRole("heading", { name: "From the web", exact: true })).toBeVisible();
  // Said before any page is listed: nobody here checked these, and what the score is not.
  await expect(results).toContainText("nobody here has checked them");
  await expect(results).toContainText("It is not a check that the page is correct");

  const pages = results.getByTestId("web-page");
  // Six came from the service. Plain http and a script address are not pages.
  await expect(pages).toHaveCount(4);
  await expect(pages.nth(0)).toHaveAttribute("data-kind", "government");
  await expect(pages.nth(0)).toContainText("Government site");
  await expect(pages.nth(0)).toContainText("narc.gov.np");
  await expect(pages.nth(0).getByTestId("web-match")).toHaveText("Match: High · 82%");
  await expect(pages.nth(1)).toHaveAttribute("data-kind", "web");
  await expect(pages.nth(1)).toContainText("Other website");
  await expect(pages.nth(1).getByTestId("web-match")).toHaveText("Match: Medium · 55%");
  await expect(pages.nth(2).getByTestId("web-match")).toHaveText("Match: Low · 20%");
  // The service called this one a government page. Its address is not under gov.np.
  await expect(pages.nth(3)).toHaveAttribute("data-kind", "web");
  await expect(pages.nth(3)).toContainText("psc.gov.np.example.com");

  const link = pages.nth(0).getByRole("link", { name: /^Fixture government page/ });
  await expect(link).toHaveAttribute("href", "https://narc.gov.np/fixture");
  // A new tab, with nothing about this page passed on.
  await expect(link).toHaveAttribute("target", "_blank");
  await expect(link).toHaveAttribute("rel", "noopener noreferrer nofollow");
  await expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
  await expect(results.locator('a[href^="http:"], a[href^="javascript:"]')).toHaveCount(0);
  await expect(results).not.toContainText("must never be linked");

  await expect(results).toContainText("Searched 9 Oct 2026");
  await expect(results).toContainText("Found with Tavily");
  // Pages were found, so no link out to a search engine is offered.
  await expect(page.getByTestId("official-search")).toHaveCount(0);
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true);
});

test("text from a web page is shown as text and never run", async ({ page }) => {
  await ask(page, QUESTIONS.web);

  const markup = page.getByTestId("web-page").nth(2);
  await expect(markup).toContainText(
    '<img src=x onerror="window.__fixtureMarkupRan=1"> stays text',
  );
  await expect(markup).toContainText("<b>Bold</b> and <script>");
  await expect(markup.locator("img, b, script")).toHaveCount(0);
  expect(
    await page.evaluate(() => (window as unknown as Record<string, unknown>).__fixtureMarkupRan),
  ).toBeUndefined();
});

test("a match is drawn in ink, never in the green that means checked", async ({ page }) => {
  await ask(page, QUESTIONS.web);
  await expect(page.getByTestId("web-match").first()).toBeVisible();

  const colours = await page.evaluate(() => {
    const probe = document.createElement("span");
    document.body.append(probe);
    probe.style.color = "var(--color-success)";
    const success = getComputedStyle(probe).color;
    probe.remove();
    const high = document.querySelector<HTMLElement>(
      '[data-testid="web-match"][data-level="high"]',
    )!;
    const bar = high.querySelector<HTMLElement>("span > span")!;
    return {
      success,
      text: getComputedStyle(high).color,
      bar: getComputedStyle(bar).backgroundColor,
      border: getComputedStyle(high).borderTopColor,
    };
  });
  expect(colours.success).toMatch(/^rgb/);
  expect(colours.text).not.toBe(colours.success);
  expect(colours.bar).not.toBe(colours.success);
  expect(colours.border).not.toBe(colours.success);
});

test("an answer from the library shows its sources and nothing from the web", async ({ page }) => {
  await ask(page, QUESTIONS.library);

  const reply = page.getByTestId("ask-reply");
  await expect(reply.getByText("From the library", { exact: true })).toBeVisible();
  await expect(reply.getByTestId("library-answer")).toContainText(
    "This is a fixture answer written for the browser tests",
  );
  // The review state is said in words, beside the answer.
  await expect(reply).toContainText("No person has yet compared it against the originals");
  await expect(reply.getByRole("heading", { name: "Sources", exact: true })).toBeVisible();
  // A numbered marker in the answer leads to the source of the same number.
  const marker = reply.getByTestId("library-answer").getByRole("link", { name: "1", exact: true });
  const target = (await marker.getAttribute("href"))!.slice(1);
  await expect(page.locator(`[id="${target}"]`)).toContainText("Fixture document one (test data)");
  await expect(page.locator(`[id="${target}"]`)).toContainText("Fetched 1 Oct 2026");
  await expect(
    reply.getByRole("link", { name: /Open the original document/ }).first(),
  ).toHaveAttribute("href", "https://psc.gov.np/fixture-one.pdf");
  // The second source is not on a verified official host, so its link is withheld.
  await expect(reply).toContainText("Link withheld");
  await expect(reply.locator('a[href*="files.example.com"]')).toHaveCount(0);

  await expect(page.getByTestId("web-results")).toHaveCount(0);
  await expect(page.getByTestId("official-search")).toHaveCount(0);
});

test("a stopped question is not searched and is not offered a search either", async ({ page }) => {
  await ask(page, QUESTIONS.stopped);

  await expect(page.getByTestId("not-answered")).toBeVisible();
  const stopped = page.getByTestId("web-stopped");
  await expect(stopped).toHaveAttribute("data-reason", "weapons");
  await expect(
    stopped.getByRole("heading", { name: "Not searched on the web", exact: true }),
  ).toBeVisible();
  await expect(stopped).toContainText("how to make or get a weapon");
  await expect(stopped).toContainText("The library was still searched");
  // Nothing anywhere on the page would search for it.
  await expect(page.getByTestId("web-results")).toHaveCount(0);
  await expect(page.getByTestId("official-search")).toHaveCount(0);
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
});

test("a question about self-harm is answered with where to find help", async ({ page }) => {
  await ask(page, QUESTIONS.selfHarm);

  const stopped = page.getByTestId("web-stopped");
  await expect(stopped).toHaveAttribute("data-reason", "self_harm");
  await expect(stopped).toContainText("national suicide prevention helpline is 1166");
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
});

test("with no pages to show, the search link is offered and says why", async ({ page }) => {
  for (const [question, why] of [
    [QUESTIONS.none, "The web search found no page it could show for this question."],
    [QUESTIONS.paused, /^Today's limit for web searches is used up\. It resumes /],
    [QUESTIONS.silent, null],
  ] as const) {
    await ask(page, question);

    // The earlier questions are still in the conversation above this one.
    const reply = page.getByTestId("ask-turn").filter({ hasText: question });
    const block = reply.getByTestId("official-search");
    await expect(
      block.getByRole("heading", { name: "Government sites", exact: true }),
    ).toBeVisible();
    if (why) await expect(reply.getByTestId("web-results-status")).toHaveText(why);
    else await expect(reply.getByTestId("web-results-status")).toHaveCount(0);
    const link = block.getByRole("link", { name: /^Search for this question/ });
    const href = new URL((await link.getAttribute("href")) ?? "");
    expect(href.host).toBe("www.google.com");
    expect(href.searchParams.get("q")).toBe(`site:gov.np ${question}`);
    // A new tab, with nothing about this page passed on.
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", "noopener noreferrer");
    await expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
    // The student is told where the question goes before they send it.
    await expect(block).toContainText("sends it your question");
    await expect(block).toContainText("agrilok has not checked the results");
  }
});

test("the first three pages are shown and the rest wait behind one control", async ({ page }) => {
  await ask(page, QUESTIONS.web);

  const results = page.getByTestId("web-results");
  const pages = results.getByTestId("web-page");
  await expect(pages).toHaveCount(4);
  for (const n of [0, 1, 2]) await expect(pages.nth(n)).toBeVisible();
  await expect(pages.nth(3)).toBeHidden();

  // A native disclosure: it opens with a click or the keyboard, and with no script.
  const more = results.getByTestId("web-more").locator("summary");
  await expect(more).toHaveText("Show 1 more");
  await more.focus();
  await page.keyboard.press("Enter");
  await expect(pages.nth(3)).toBeVisible();
  await expect(pages.nth(3)).toContainText("psc.gov.np.example.com");
});

test("with three pages or fewer there is nothing to unfold", async ({ page }) => {
  await ask(page, QUESTIONS.unscored);

  await expect(page.getByTestId("web-page")).toHaveCount(1);
  await expect(page.getByTestId("web-more")).toHaveCount(0);
});

test("a page that came with no score shows no match, and says where it was found", async ({
  page,
}) => {
  await ask(page, QUESTIONS.unscored);

  const results = page.getByTestId("web-results");
  const found = results.getByTestId("web-page");
  await expect(found).toHaveCount(1);
  await expect(found).toContainText("Other website");
  await expect(found).toContainText("en.wikipedia.org");
  await expect(found.getByRole("link", { name: /^Fixture encyclopedia page/ })).toHaveAttribute(
    "href",
    "https://en.wikipedia.org/wiki/Fixture",
  );
  // No score came with it, so none is shown and none is explained.
  await expect(results.getByTestId("web-match")).toHaveCount(0);
  await expect(results).not.toContainText("Match");
  // It is still said that nobody here checked the page, and where it came from.
  await expect(results).toContainText("nobody here has checked them");
  await expect(results).toContainText("Found with Wikipedia");
});

test("web pages are still shown while new answers are paused", async ({ page }) => {
  await ask(page, QUESTIONS.quota);

  await expect(page.getByTestId("not-answered")).toContainText(
    "Today's limit for writing new answers has been reached",
  );
  await expect(page.getByTestId("web-page")).toHaveCount(1);
});

test("a question with personal details is stopped on this server and sent nowhere", async ({
  page,
}) => {
  // A wording of its own, so it can be looked for among what the service was sent.
  const question = `My phone is 9841234567, what is soil? ${test.info().project.name}`;
  await ask(page, question);

  await expect(page.getByTestId("ask-error")).toContainText("phone number or email");
  // The question is left in the box to be fixed, and nothing was drawn as a reply.
  await expect(page.getByRole("textbox", { name: "Your question", exact: true })).toHaveValue(
    question,
  );
  await expect(page.getByTestId("ask-reply")).toHaveCount(0);
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
  const asked = await askedOfService();
  test.skip(asked === null, "No stand-in answer service to inspect.");
  expect(asked!.map((entry) => entry.question)).not.toContain(question);
});

test("when the answer service is down, the demo notes answer and say so", async ({ page }) => {
  await ask(page, "How many marks does a wrong answer lose?");

  const reply = page.getByTestId("ask-reply");
  await expect(reply.getByTestId("demo-answer")).toBeVisible();
  await expect(reply).toContainText("The answer service cannot be reached just now");
  await expect(reply).toContainText("The web is not searched in this mode");
  await expect(page.getByTestId("web-results")).toHaveCount(0);
  await expect(page.getByTestId("official-search")).toHaveCount(0);

  await ask(page, outsideTheLibrary);
  await expect(page.getByText("Not in the library", { exact: true })).toBeVisible();
  // Only the service can judge whether a question may be searched for.
  await expect(page.getByTestId("official-search")).toHaveCount(0);
  await expect(page.locator('a[href*="google.com"]')).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Search the syllabus", exact: true })).toBeVisible();
});

test("the prototype's paused state still shows", async ({ page, context }) => {
  await context.addCookies([{ name: "agrilok_sim", value: "ai", url: origin }]);

  await ask(page, QUESTIONS.library);

  // The switch is a prototype state: it is shown from the prototype's own engine.
  await expect(page.getByText("New answers are paused", { exact: true })).toBeVisible();
  await expect(page.getByTestId("library-answer")).toHaveCount(0);
});

test("too many questions and an unreadable one are said beside the box", async ({ page }) => {
  await ask(page, QUESTIONS.rateLimited);
  await expect(page.getByTestId("ask-error")).toHaveText(
    "Too many questions in a short time. Please wait a minute and ask again.",
  );

  await ask(page, QUESTIONS.unreadable);
  await expect(page.getByTestId("ask-error")).toHaveText(
    "That could not be read as a question. Please write it in words.",
  );
  await expect(page.getByTestId("ask-reply")).toHaveCount(0);
});

test("a Nepali reader gets the web pages in Nepali", async ({ page, context }) => {
  await context.addCookies([{ name: "agrilok_lang", value: "ne", url: origin }]);

  await ask(page, QUESTIONS.web, { field: "तपाईंको प्रश्न", send: "सोध्नुहोस्" });

  const results = page.getByTestId("web-results");
  await expect(results.getByText("वेब खोज", { exact: true })).toBeVisible();
  await expect(results.getByTestId("web-page").first()).toContainText("सरकारी साइट");
  await expect(results.getByTestId("web-match").first()).toHaveText("मिलान: उच्च · ८२%");
  await expect(results.getByTestId("web-page").nth(1)).toContainText("अन्य वेबसाइट");
});

test("a stored refusal shows the same web pages on its own page", async ({ page }) => {
  await page.goto("/answers/fixture-web");

  await expect(page.locator("main h1")).toHaveText(QUESTIONS.web);
  await expect(page.getByTestId("web-page")).toHaveCount(4);
  await expect(page.getByTestId("web-match").first()).toHaveText("Match: High · 82%");

  await page.goto("/answers/fixture-stopped");
  await expect(page.getByTestId("web-stopped")).toHaveAttribute("data-reason", "weapons");
  await expect(page.getByTestId("official-search")).toHaveCount(0);
});
