import { expect, test } from "@playwright/test";

import { origin } from "./support";

// The demo band follows the address a visitor used (lib/demo-banner.ts): on
// for a public site, off on a developer's machine, with nothing to remember
// at deploy time. A browser cannot change its Host header, so the page is
// requested directly, the way a visitor's request would arrive.

const page4 = "/level-4/lumbini/agri-extension";
const cookies = "agrilok_lang=en; agrilok_profile=1|level_4|lumbini|agri_extension|";

test("a visitor on a public address sees the demo band", async ({ request }) => {
  const response = await request.get(`${origin}${page4}`, {
    headers: { host: "agrilok.example.org", cookie: cookies },
  });
  expect(response.status()).toBe(200);
  expect(await response.text()).toContain('data-testid="demo-notice"');
});

test("on the developer's own machine the band stays off", async ({ request }) => {
  const response = await request.get(`${origin}${page4}`, { headers: { cookie: cookies } });
  expect(response.status()).toBe(200);
  expect(await response.text()).not.toContain('data-testid="demo-notice"');
});
