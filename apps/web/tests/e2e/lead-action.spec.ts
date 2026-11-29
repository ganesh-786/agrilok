import { expect, test, type Page } from "@playwright/test";

import { origin } from "./support";

// The filled block at the top of Home and Practice carries the page's main
// action. On a phone its photograph sits above the text, and the text column
// was once sized to the block's whole height, so it ran past the block's
// clipped edge and took the action with it: in the page, but invisible. The
// overflow showed on the page as first drawn, so it is measured before any
// scrolling, and the action is then hit-tested where a thumb would land.

const l4 = "/level-4/lumbini/agri-extension";

test.beforeEach(async ({ context }) => {
  await context.addCookies([
    { name: "agrilok_lang", value: "ne", url: origin },
    { name: "agrilok_profile", value: "1|level_4|lumbini|agri_extension|", url: origin },
  ]);
});

async function expectActionShown(page: Page, path: string, block: string) {
  await page.goto(path, { waitUntil: "networkidle" });
  const section = page.locator(block).first();
  const fits = await section.evaluate((node) => {
    const outer = node.getBoundingClientRect();
    const body = node.querySelector(".lead-body")!.getBoundingClientRect();
    const action = node.querySelector(".lead-body a.btn")!.getBoundingClientRect();
    return { body: body.bottom <= outer.bottom + 0.5, action: action.bottom <= outer.bottom + 0.5 };
  });
  expect(fits).toEqual({ body: true, action: true });

  const action = section.locator(".lead-body a.btn");
  await action.scrollIntoViewIfNeeded();
  const onTop = await action.evaluate((el) => {
    const box = el.getBoundingClientRect();
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    return !!hit && el.contains(hit);
  });
  expect(onTop).toBe(true);
}

test("Home's main action is inside its block and can be tapped", async ({ page }) => {
  await expectActionShown(page, l4, ".lead-block");
});

test("Practice's quick start is inside its block and can be tapped", async ({ page }) => {
  await expectActionShown(page, `${l4}/practice`, "section[aria-labelledby=quick]");
});
