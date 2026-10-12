import { describe, expect, it } from "vitest";

import type { AskResponse, ReasonCode, WebPage, WebResults } from "@/lib/types";
import { nextStepAfter, shownMatch, webAddress } from "@/lib/web-results";

const page = (url: string, over: Partial<WebPage> = {}): WebPage => ({
  title: "A page",
  url,
  host: "ignored.example",
  extract: "What it says.",
  ...over,
});

function refusal(code: ReasonCode | null, web?: WebResults | null) {
  const result: Pick<AskResponse, "status" | "reason" | "web"> = {
    status: code === "quota" || code === "unavailable" ? "unavailable" : "refused",
    reason: code ? { code, detail: null } : null,
  };
  if (web !== undefined) result.web = web;
  return result;
}

const found = (over: Partial<WebResults> = {}): WebResults => ({
  status: "ok",
  pages: [
    page("https://narc.gov.np/rice", {
      title: "Rice, NARC",
      extract: "On rice.",
      kind: "government",
      score: 0.82,
      match: "high",
    }),
  ],
  provider: "tavily",
  fetched_on: "2026-10-08",
  resumes_at: null,
  blocked: null,
  ...over,
});

describe("which addresses may be linked, and which are government sites", () => {
  it.each([
    ["https://psc.gov.np/notice/1", "psc.gov.np"],
    ["https://ppsc.lumbini.gov.np/", "ppsc.lumbini.gov.np"],
    ["https://www.NARC.gov.np/a?b=c#d", "narc.gov.np"],
    ["https://gov.np/x", "gov.np"],
    ["https://moald.gov.np:443/content/36/", "moald.gov.np"],
  ])("links %s as a government site", (address, host) => {
    expect(webAddress(address)).toMatchObject({ host, government: true });
    expect(webAddress(address)?.href.startsWith("https://")).toBe(true);
  });

  it.each([
    ["https://www.fao.org/nepal/en/", "fao.org"],
    ["https://en.wikipedia.org/wiki/Rice", "en.wikipedia.org"],
    ["https://afu.edu.np/notice", "afu.edu.np"],
    // Not government sites, however much the address says "gov.np".
    ["https://psc.gov.np.example.com/", "psc.gov.np.example.com"],
    ["https://example.com/psc.gov.np", "example.com"],
    ["https://example.com/?next=https://psc.gov.np", "example.com"],
    ["https://fakegov.np/", "fakegov.np"],
    ["https://xgov.np/", "xgov.np"],
    ["https://gov.np.evil.np/", "gov.np.evil.np"],
  ])("links %s as another website", (address, host) => {
    expect(webAddress(address)).toMatchObject({ host, government: false });
  });

  it.each([
    "http://psc.gov.np/notice/1",
    "http://example.com/x",
    "https://psc.gov.np@evil.example.com/",
    // Nothing the API sends carries a login, a backslash or a space, so an
    // address that does is not one of ours.
    "https://someone@psc.gov.np/x",
    "https://some:one@example.com/x",
    "https://psc.gov.np/a\\b",
    "https://psc.gov.np/a b",
    "https://evil.example.com\\@psc.gov.np/",
    "https://evil.example.com\\.psc.gov.np/x",
    "https://psc.gov.np:8443/",
    "https://example.com:8080/x",
    "https://psc.gov.np /x",
    "https://psc.gov.np/\nx",
    "//psc.gov.np/x",
    "javascript:alert(1)//psc.gov.np",
    "data:text/html,<script>alert(1)</script>",
    "ftp://psc.gov.np/x",
    "file:///etc/passwd",
    "psc.gov.np",
    // Not on the public web: an address, or a private or reserved name.
    "https://[::1]/gov.np",
    "https://127.0.0.1/admin",
    "https://192.168.1.1/",
    "https://2130706433/",
    "https://0x7f.0.0.1/",
    "https://localhost/x",
    "https://intranet/x",
    "https://printer.local/",
    "https://db.internal/x",
    "https://evil.example/x",
    "https://a.test/x",
    "https://abcdefghijklmnop.onion/",
    "",
  ])("never links %s", (address) => {
    expect(webAddress(address)).toBeNull();
  });

  it("never links something that is not text", () => {
    expect(webAddress(null)).toBeNull();
    expect(webAddress(undefined)).toBeNull();
    expect(webAddress(12)).toBeNull();
    expect(webAddress({ href: "https://psc.gov.np" })).toBeNull();
  });
});

describe("the match shown for a page", () => {
  it("is the API's word and the score as a whole percentage", () => {
    expect(shownMatch("high", 0.82)).toEqual({ level: "high", percent: 82 });
    expect(shownMatch("medium", 0.555)).toEqual({ level: "medium", percent: 56 });
    expect(shownMatch("low", 0)).toEqual({ level: "low", percent: 0 });
    expect(shownMatch("high", 1)).toEqual({ level: "high", percent: 100 });
  });

  it.each([
    [null, 0.8],
    [undefined, 0.8],
    ["certain", 0.8],
    ["high", null],
    ["high", undefined],
    ["high", "0.8"],
    ["high", Number.NaN],
    ["high", 1.4],
    ["high", -0.1],
    ["high", Number.POSITIVE_INFINITY],
  ])("is nothing at all for (%s, %s), never a made-up one", (match, score) => {
    expect(shownMatch(match, score)).toBeNull();
  });
});

describe("what follows a refusal", () => {
  it("shows the web pages the API found, and no link out", () => {
    expect(nextStepAfter(refusal("no_sources", found()))).toEqual({
      kind: "pages",
      pages: [
        {
          title: "Rice, NARC",
          href: "https://narc.gov.np/rice",
          host: "narc.gov.np",
          extract: "On rice.",
          government: true,
          match: { level: "high", percent: 82 },
        },
      ],
      searchedOn: "2026-10-08",
      provider: "tavily",
    });
  });

  it("keeps the API's order and decides for itself which pages are government sites", () => {
    const step = nextStepAfter(
      refusal(
        "model_insufficient",
        found({
          pages: [
            // The API says "government". The address says otherwise, and the address wins.
            page("https://notes.example.com/rice", {
              title: "A blog",
              kind: "government",
              score: 0.9,
              match: "high",
            }),
            page("https://moald.gov.np/policy", {
              title: "  ",
              extract: "  The policy.  ",
              kind: "web",
              score: 0.5,
              match: "medium",
            }),
            page("javascript:alert(1)", { title: "Not a page" }),
            page("https://10.0.0.1/x", { title: "An address" }),
            // From an API older than the match: shown, with no match.
            page("https://old.gov.np/x", { title: "Older" }),
          ],
        }),
      ),
    );

    expect(step).toMatchObject({
      kind: "pages",
      pages: [
        {
          title: "A blog",
          host: "notes.example.com",
          government: false,
          match: { level: "high", percent: 90 },
        },
        {
          // A page with no title is named by its host, read from the address itself.
          title: "moald.gov.np",
          href: "https://moald.gov.np/policy",
          extract: "The policy.",
          government: true,
          match: { level: "medium", percent: 50 },
        },
        { title: "Older", host: "old.gov.np", government: true, match: null },
      ],
    });
  });

  it("says the web was not searched, and offers no link, for a question the guard stopped", () => {
    for (const reason of ["weapons", "sexual", "self_harm", "exam_malpractice"] as const) {
      expect(
        nextStepAfter(
          refusal("no_sources", found({ status: "blocked", pages: [], blocked: reason })),
        ),
      ).toEqual({ kind: "stopped", reason });
    }
    // A kind this build has no words for is still a stop, never a link.
    expect(
      nextStepAfter(
        refusal("no_sources", found({ status: "blocked", pages: [], blocked: "something_new" })),
      ),
    ).toEqual({ kind: "stopped", reason: "other" });
    expect(
      nextStepAfter(refusal("quota", found({ status: "blocked", pages: [], blocked: null }))),
    ).toEqual({ kind: "stopped", reason: "other" });
    // Pages sent beside a stop are not shown.
    expect(
      nextStepAfter(refusal("no_sources", found({ status: "blocked", blocked: "drugs" }))),
    ).toEqual({ kind: "stopped", reason: "drugs" });
  });

  it("falls back to the search link when no page is usable, and says nothing was found", () => {
    const none = { kind: "link", why: "none", resumesAt: null };

    expect(nextStepAfter(refusal("no_sources", found({ status: "none", pages: [] })))).toEqual(
      none,
    );
    expect(
      nextStepAfter(refusal("no_sources", found({ pages: [page("http://blog.example.com/x")] }))),
    ).toEqual(none);
    expect(nextStepAfter(refusal("no_sources", found({ pages: [] })))).toEqual(none);
  });

  it("falls back to the search link while web results are paused, and says until when", () => {
    expect(
      nextStepAfter(
        refusal(
          "support_check",
          found({ status: "paused", pages: [], resumes_at: "2026-10-09T07:00:00Z" }),
        ),
      ),
    ).toEqual({ kind: "link", why: "paused", resumesAt: "2026-10-09T07:00:00Z" });
    expect(nextStepAfter(refusal("quota", found({ status: "unavailable", pages: [] })))).toEqual({
      kind: "link",
      why: "unavailable",
      resumesAt: null,
    });
  });

  it("offers the search link with no comment when the API said nothing about the web", () => {
    const silent = { kind: "link", why: null, resumesAt: null };

    // An API older than this change, a stored refusal with no pages on file,
    // and a search that is switched off all look the same to a student.
    expect(nextStepAfter(refusal("no_sources"))).toEqual(silent);
    expect(nextStepAfter(refusal("no_sources", null))).toEqual(silent);
    expect(nextStepAfter(refusal("no_sources", found({ status: "off", pages: [] })))).toEqual(
      silent,
    );
    // A refusal with no reason recorded is shown as "no sources".
    expect(nextStepAfter(refusal(null))).toEqual(silent);
  });

  it("offers nothing after an answer, whatever came with it", () => {
    expect(nextStepAfter({ status: "answered", reason: null, web: found() })).toEqual({
      kind: "nothing",
    });
  });

  it("offers nothing after a question refused for personal details or blocked by the provider", () => {
    for (const code of ["personal_data", "blocked"] as const) {
      expect(nextStepAfter(refusal(code, found()))).toEqual({ kind: "nothing" });
      expect(nextStepAfter(refusal(code))).toEqual({ kind: "nothing" });
    }
  });
});
