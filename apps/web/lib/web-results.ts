// What to show after a refusal: web pages the API found, a plain statement
// that the web was not searched, or the link that opens a search
// (ADR-0014, ADR-0015).
//
// The API searches the web side by side with the library. When the library
// cannot answer, its response carries the pages found. They are pages to
// read, never an answer: nothing here is written by a model, and none of it
// is part of agrilok's reviewed library.
//
// A question the API's guard stops is never searched for, and nothing here
// offers to search for it either. The link that opens a search in a new tab
// (lib/official-search.ts) is the fallback for every other case where there
// are no pages to show in the app.

import { searchIsOffered } from "@/lib/official-search";
import { WEB_STOP_REASONS, type AskResponse, type WebMatch, type WebStopReason } from "@/lib/types";

const GOVERNMENT_DOMAIN = "gov.np";
// One label of a host name as it is registered. The browser has already
// turned a name in another script into its "xn--" form.
const LABEL = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
// Endings that are not on the public web. The API keeps the same list
// (tools/web_search.py).
const PRIVATE_ENDINGS = new Set([
  "localhost",
  "local",
  "internal",
  "intranet",
  "lan",
  "home",
  "corp",
  "test",
  "invalid",
  "example",
  "onion",
]);

export type WebAddress = { href: string; host: string; government: boolean };

/**
 * A page address as a link, or null if it is not a plain https page on a
 * public host.
 *
 * The API has already dropped everything else. This checks again because a
 * link is the one thing here a student can be hurt by, and it costs nothing.
 * The host is read by the browser's own parser, so what is checked is what
 * the browser will open. Whether the page is a government site is decided
 * here too, from that same host, and never taken on anyone's word.
 */
export function webAddress(address: unknown): WebAddress | null {
  if (typeof address !== "string") return null;
  const trimmed = address.trim();
  // A backslash or a space is how one parser is made to see a different host
  // than another. No real page address needs either.
  if (!trimmed || /[\\\s]/.test(trimmed) || /\p{Cc}/u.test(trimmed)) return null;
  let url: URL;
  try {
    url = new URL(trimmed);
  } catch {
    return null;
  }
  if (url.protocol !== "https:" || url.username || url.password || url.port) return null;
  const host = url.hostname.toLowerCase().replace(/\.$/, "");
  const labels = host.split(".");
  const ending = labels[labels.length - 1] ?? "";
  // A name with a dot whose every label is a registered one. That rules out
  // an address in brackets, "localhost" and a bare intranet name.
  if (host.length > 253 || labels.length < 2 || !labels.every((label) => LABEL.test(label))) {
    return null;
  }
  // An ending of digits is an IP address written as a name.
  if (/^[0-9]+$/.test(ending) || PRIVATE_ENDINGS.has(ending)) return null;
  return {
    href: url.toString(),
    host: host.replace(/^www\./, ""),
    government: host === GOVERNMENT_DOMAIN || host.endsWith(`.${GOVERNMENT_DOMAIN}`),
  };
}

const MATCHES: ReadonlySet<string> = new Set<WebMatch>(["high", "medium", "low"]);

/**
 * The match to show for a page: the API's word for it and the score as a
 * whole percentage, or null when either is missing. Nothing is made up: a
 * page that came with no score is shown with no match at all.
 */
export function shownMatch(
  match: unknown,
  score: unknown,
): { level: WebMatch; percent: number } | null {
  if (typeof match !== "string" || !MATCHES.has(match)) return null;
  if (typeof score !== "number" || !Number.isFinite(score) || score < 0 || score > 1) return null;
  return { level: match as WebMatch, percent: Math.round(score * 100) };
}

export type WebPageView = {
  title: string;
  href: string;
  host: string;
  extract: string;
  government: boolean;
  match: { level: WebMatch; percent: number } | null;
};

export type NextStep =
  // Answered, or a refusal a search must not follow (personal details, or one
  // the model's provider blocked).
  | { kind: "nothing" }
  // Web pages, shown in the app.
  | { kind: "pages"; pages: WebPageView[]; searchedOn: string | null; provider: string | null }
  // The web was not searched, on purpose. No link is offered either.
  | { kind: "stopped"; reason: WebStopReason | "other" }
  // No pages to show, so the link that opens a search, with the reason if there is one.
  | { kind: "link"; why: "none" | "paused" | "unavailable" | null; resumesAt: string | null };

const STOP_REASONS: ReadonlySet<string> = new Set(WEB_STOP_REASONS);

export function nextStepAfter(result: Pick<AskResponse, "status" | "reason" | "web">): NextStep {
  if (result.status === "answered") return { kind: "nothing" };
  // A refusal with no reason recorded is shown as "no sources", so it is treated as one.
  if (!searchIsOffered(result.reason?.code ?? "no_sources")) return { kind: "nothing" };
  const web = result.web ?? null;
  // No word about the web at all: the search is switched off, or a stored
  // refusal has no pages on file. Reading a stored answer never searches.
  if (!web || web.status === "off") return { kind: "link", why: null, resumesAt: null };
  if (web.status === "blocked") {
    // A kind this build does not know is still a stop. It is never read as
    // "nothing was said", which would offer the link.
    const reason = web.blocked ?? "";
    return {
      kind: "stopped",
      reason: STOP_REASONS.has(reason) ? (reason as WebStopReason) : "other",
    };
  }
  if (web.status !== "ok") {
    const known = web.status === "none" || web.status === "paused" || web.status === "unavailable";
    return { kind: "link", why: known ? web.status : null, resumesAt: web.resumes_at ?? null };
  }
  const pages = web.pages.flatMap((page) => {
    const address = webAddress(page.url);
    if (!address) return [];
    return [
      {
        title: page.title.trim() || address.host,
        href: address.href,
        host: address.host,
        extract: page.extract.trim(),
        government: address.government,
        match: shownMatch(page.match, page.score),
      },
    ];
  });
  if (!pages.length) return { kind: "link", why: "none", resumesAt: null };
  return { kind: "pages", pages, searchedOn: web.fetched_on, provider: web.provider };
}
