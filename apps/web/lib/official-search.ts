// A next step for a question the library could not answer: a web search
// limited to Nepal's government sites, opened by the student in their own
// browser.
//
// agrilok fetches nothing, generates nothing and learns nothing from it. A gap
// in the library is never filled from outside the reviewed sources (ADR-0003);
// it is pointed at. So this builds an address and stops there.
//
// "gov.np" names are issued by the government's National Information
// Technology Center, not by the public .np registrar, which keeps the search
// on government sites. That is wider than the source whitelist: the results
// are not sources agrilok has reviewed, and the interface says so.
//
// The address is a search engine's, which is not an official host. It is the
// one deliberate exception to "link only to verified official addresses"
// (lib/official-links.ts). To keep it one, the address is built only here, it
// is always labelled as a search, and it is never offered for a question
// refused for carrying personal details: that question must not leave.

import type { ReasonCode } from "@/lib/types";

export const SEARCH_HOST = "www.google.com";
const SEARCH_URL = `https://${SEARCH_HOST}/search?q=`;
const SCOPE = "site:gov.np";

// The whole address. A Devanagari letter is nine characters once encoded, so a
// long Nepali question would otherwise make an address some browsers and
// proxies cut short.
const MAX_URL_LENGTH = 2000;

// Characters a search engine reads as instructions rather than words: quoted
// phrases, "site:" and its kind, alternatives and grouping. A question is
// searched as words only. Nothing in it may narrow, widen or redirect the
// scope, including a question someone else wrote and shared as a link.
// Straight and curly quotes, guillemets, colon, pipe, brackets, asterisk.
const OPERATOR_CHARACTERS = /["“”„«»:|()*]/g;
const CONTROL_CHARACTERS = /\p{Cc}/gu;
// A leading minus excludes a word. Hyphen, the Unicode dashes and the minus sign.
const LEADING_MINUS = /^[-‐-―−]+/;
const BOOLEAN_WORD = /^(OR|AND)$/;

function searchWords(question: string): string[] {
  return question
    .normalize("NFC")
    .replace(CONTROL_CHARACTERS, " ")
    .replace(OPERATOR_CHARACTERS, " ")
    .split(/\s+/)
    .map((word) => word.replace(LEADING_MINUS, ""))
    .map((word) => (BOOLEAN_WORD.test(word) ? word.toLowerCase() : word))
    .filter(Boolean);
}

/**
 * The address of a search for `question` on government sites, or null when
 * the question has no words to search for.
 *
 * The scope comes first, so shortening a long question can never drop it.
 */
export function officialSearchUrl(question: string): string | null {
  const words = searchWords(question);
  if (!words.length) return null;
  let query = SCOPE;
  let kept = 0;
  for (const word of words) {
    const next = `${query} ${word}`;
    if (SEARCH_URL.length + encodeURIComponent(next).length > MAX_URL_LENGTH) break;
    query = next;
    kept += 1;
  }
  // A single word too long to fit is not a question worth sending.
  return kept ? `${SEARCH_URL}${encodeURIComponent(query)}` : null;
}

// Refusals after which a search is a fair next step: the library does not
// hold the answer, could not confirm one, or cannot write one just now.
// Left out on purpose: "personal_data" (the question must not go anywhere)
// and "blocked" (the provider judged the question itself unsafe).
const SEARCHABLE_REASONS: ReadonlySet<ReasonCode> = new Set([
  "no_sources",
  "model_insufficient",
  "support_check",
  "quota",
  "unavailable",
  "model_error",
]);

export function searchIsOffered(reason: ReasonCode | null | undefined): boolean {
  return reason != null && SEARCHABLE_REASONS.has(reason);
}
