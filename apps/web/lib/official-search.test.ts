import { describe, expect, it } from "vitest";

import { checkOfficialLink } from "@/lib/official-links";
import { SEARCH_HOST, officialSearchUrl, searchIsOffered } from "@/lib/official-search";
import type { ReasonCode } from "@/lib/types";

/** The search words an address carries, as the search engine will read them. */
function queryOf(address: string | null): string {
  if (!address) throw new Error("expected an address");
  return new URL(address).searchParams.get("q") ?? "";
}

describe("a search of government sites", () => {
  it("opens the search engine, limited to gov.np, with the question as asked", () => {
    const address = officialSearchUrl("What is integrated pest management?");

    expect(address).toBe(
      "https://www.google.com/search?q=site%3Agov.np%20What%20is%20integrated%20pest%20management%3F",
    );
    expect(new URL(address ?? "").host).toBe(SEARCH_HOST);
  });

  it("keeps a Nepali question whole", () => {
    const question = "प्राङ्गारिक मल भनेको के हो?";

    expect(queryOf(officialSearchUrl(question))).toBe(`site:gov.np ${question}`);
  });

  it("searches a question as words, so nothing in it can change where the search looks", () => {
    const crafted = '"exact phrase" OR site:example.com -gov.np (a) b|c * AND “d” −e';

    const query = queryOf(officialSearchUrl(crafted));

    expect(query).toBe("site:gov.np exact phrase or site example.com gov.np a b c and d e");
    expect(query.match(/site:/g)).toHaveLength(1);
    expect(query).not.toMatch(/["“”|()*]/);
    expect(query).not.toMatch(/(^|\s)-/);
    expect(query).not.toMatch(/\b(OR|AND)\b/);
  });

  it("reads line breaks and tabs in a pasted question as spaces", () => {
    expect(queryOf(officialSearchUrl("soil\r\n\tfertility\u0000 status"))).toBe(
      "site:gov.np soil fertility status",
    );
  });

  it("shortens a long question at a word, never the scope, and stays a short address", () => {
    const words = Array.from({ length: 250 }, (_, i) => `माटो${i}`);
    const address = officialSearchUrl(words.join(" "));

    expect(address).not.toBeNull();
    expect(address?.length).toBeLessThanOrEqual(2000);
    const kept = queryOf(address).split(" ");
    expect(kept[0]).toBe("site:gov.np");
    // Whole words from the start of the question, in order, and not all of them.
    expect(kept.slice(1)).toEqual(words.slice(0, kept.length - 1));
    expect(kept.length - 1).toBeGreaterThan(10);
    expect(kept.length - 1).toBeLessThan(words.length);
  });

  it("offers nothing when there is no word to search for", () => {
    expect(officialSearchUrl("")).toBeNull();
    expect(officialSearchUrl("  \n\t ")).toBeNull();
    expect(officialSearchUrl('"" () : | * -')).toBeNull();
    expect(officialSearchUrl("क".repeat(1000))).toBeNull();
  });

  it("is a search engine's address, which the official-link check still refuses", () => {
    // The exception is this one address built in one place, not a wider list.
    const address = officialSearchUrl("seed act");

    expect(checkOfficialLink(address)).toMatchObject({ ok: false, reason: "not_official" });
  });
});

describe("when a search is offered", () => {
  it("follows a refusal the library, the check or the quota caused", () => {
    const offered: ReasonCode[] = [
      "no_sources",
      "model_insufficient",
      "support_check",
      "quota",
      "unavailable",
      "model_error",
    ];

    expect(offered.filter(searchIsOffered)).toEqual(offered);
  });

  it("never follows a question refused for personal details, or one the provider blocked", () => {
    expect(searchIsOffered("personal_data")).toBe(false);
    expect(searchIsOffered("blocked")).toBe(false);
    expect(searchIsOffered(null)).toBe(false);
    expect(searchIsOffered(undefined)).toBe(false);
  });
});
