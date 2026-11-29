# ADR-0016: Ask Wikipedia's search when the web search cannot run

- **Status:** Proposed
- **Date:** 2026-10-12
- **Deciders:** @ganesh-786
- **Supersedes / Superseded by:** none. It adds a second search behind the one
  in [ADR-0015](0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md)
  and changes one line of
  [ADR-0014](0014-tools-behind-mcp-and-government-web-results.md), decision 6:
  when the search is paused or has failed, the student may now be shown pages
  from Wikipedia before the search link is offered.

**This record was written after the code.** The fallback was written on
2026-10-09 and cited this number from the start, with no file behind it. A
preflight on 2026-10-12 found the gap. The owner chose the same day to keep
the fallback on and have it recorded. That is the wrong order, and it is said
here so the record is not read as a decision made before the work.

## Context

The web search of ADR-0015 needs a key, and it stops in three ordinary cases:
no key is set, the day's ceiling of 30 searches is used up, or the provider
fails. In each, a refused student got only a link that opens a search in
another tab, which the owner had rejected as the main answer to a refusal on
2026-10-08 (ADR-0014, Option A). On 2026-10-09 no key was set on the
development machine at all, so that was every refusal.

The forces:

- **Rule 1 does not move.** Nothing is written from a page and no model is
  shown one, as in ADR-0014 and ADR-0015.
- **The crawl policy.** It promises that only whitelisted domains are
  crawled and that `robots.txt` is always honoured. Wikipedia is not in the
  whitelist, and its `robots.txt` asks crawlers to stay out of `/w/`, which
  is where its search API lives.
- **Privacy.** A second outside service would receive words from a student's
  question.
- **The free tier.** A fallback that needs another key or another allowance
  fails in the same cases as the first.
- **No score.** Wikipedia's search returns pages with no measure of how well
  each fits. Asked for the dose of urea for rice on 2026-10-09 it returned
  "Melamine" and "Caffeine". Shown as they come, such pages are noise with
  nothing to mark them as noise.
- **One maintainer.** What is shown must be decided by a rule that can be
  read and tested exactly.

## Options considered

### Option A - Nothing more: keep the link

No new service, no new exposure. On a day the search is paused, or on any
machine with no key, every refused student leaves the app to search. Kept as
what happens when this fallback is switched off or finds nothing.

### Option B - A second search provider with its own key

Covers the open web again. It is another account, another key to keep secret
and another set of terms, and with no key set it does nothing, which is the
case that started this.

### Option C - Wikipedia's search, showing whatever it returns

Needs no key. The pages are whatever contains the words of the question, with
no score, so most are beside the point and nothing tells a student which.

### Option D - Wikipedia's search, showing only pages the question names

The same request, with one rule on what is kept: a page is shown only when
every word of its title is a word of the question. "Who is Donald Trump"
keeps "Donald Trump" and drops "Trump family". It finds little, and what it
finds is what was asked about.

## Decision

Do Option D.

1. **When it is asked.** Only when the first search has no key, has used up
   its day or has failed. When the first search ran, what it found stands,
   including that it found nothing.
2. **Only after the library has refused.** The first search runs beside the
   library because its allowance is ours to spend. Wikipedia is not ours, so
   a question the library answers never leaves for it.
3. **What is sent.** The words of the question that say what it is about,
   with the filler removed, and nothing else. To `en.wikipedia.org`, or to
   `ne.wikipedia.org` for a question written in Devanagari. The two hosts
   are fixed in code, so a question cannot choose where a request goes.
4. **What is never sent.** A question that looks as if it carries a phone
   number or an email, and a question the guard of ADR-0015 stops. Both are
   refused before either search, inside the tool.
5. **What is shown.** A page whose title the question names, that is not a
   list of the things a word can mean, and that is on the Wikipedia that was
   asked. Its title, its address and the opening two sentences of the
   article. No score came with it, so no match is shown and none is made up.
6. **Asked a second way before saying nothing was found.** Wikipedia's
   search wants every word to be in a page. For "what is agronomy on this
   phase" that hid the article on agronomy (2026-10-12). When the first
   request names no page, one more asks for pages with any of the words, and
   rule 5 still decides what is kept. Both requests share the one wait a
   search is allowed. "Nothing was found" is stored only when every way was
   asked.
7. **Asked the way Wikipedia asks programs to ask.** Every request names
   this project and gives a contact. One request at a time for the whole
   process. `maxlag` is set, and a busy or limiting reply ends the search
   with no retry. Results are stored for seven days. Our own ceiling of 30
   new searches a minute holds besides.
8. **Pages are still never an answer.** ADR-0014's decision 4 stands word for
   word.
9. **This is not crawling, and the crawl policy now says so.** A crawler
   walks a site's pages and keeps them. This is one question to the
   interface Wikipedia publishes for programs, under the rules it publishes
   for them, keeping a title, an address and two sentences. The crawler
   itself still never touches Wikipedia, and Wikipedia does not enter the
   source whitelist, because nothing from it enters the library.
   [docs/crawl-policy.md](../crawl-policy.md) gains a section that names
   search services as a separate thing with their own rules.
10. **It can be switched off.** `WEB_SEARCH_FALLBACK=off` asks nobody.

## Consequences

### Good

- A refused student on a machine with no key, or on a day the search is
  paused, can still be handed the page about what they asked.
- What is shown is decided by one rule with a test for each case, not by a
  score nobody here set.
- No key, no account, no allowance to run out.
- A question the library answers is never sent.

### Bad

- **Our reading of `robots.txt` is our own.** The policy says "always", and
  this calls a path that file disallows. The argument in decision 9 is that
  the file speaks to crawlers and the API has its own published rules. Nobody
  at Wikimedia has been asked. If they object, or block the user-agent, the
  fallback is switched off the same day and this record is superseded.
- **A second outside service receives words from a student's question.**
  Fewer than the first search gets, and only for a refused question, but it
  is one more party, and the privacy page did not say so until this record.
- **The contact address in the user-agent goes to Wikipedia with every
  request.** It is the same public address the crawler gives.
- **Wikipedia is not an authority.** Anyone can edit it. It is marked "Other
  website" and "not checked", like any other page from the web.
- **It finds little.** A page is shown only when the question names it, so a
  question about a relationship or a quantity usually gets nothing.
- **The Nepali Wikipedia is small**, and its titles are matched by the same
  word rules as retrieval, which a native speaker has not reviewed.
- **Two searches sit behind one result**, with separate stores so that what
  one found is never served as the other's.
- **It was built before it was recorded.**

### Neutral

- [docs/privacy.md](../privacy.md) and
  [docs/data-governance.md](../data-governance.md) name Wikipedia as a
  receiver of question words.
- `.env.example` lists `WEB_SEARCH_FALLBACK`, `WEB_SEARCH_USER_AGENT` and
  `WEB_SEARCH_FALLBACK_PER_MINUTE`.
- A third search, or another encyclopedia, is a new decision.

## Verification

This decision is wrong if any of these is observed:

- Wikimedia objects to the calls, or blocks the user-agent.
- A page is shown that the question does not name, or a page from any host
  but the two fixed ones.
- A question with personal details, or one the guard stops, reaches
  Wikipedia. Or any question reaches it beside the library and not after it.
- More than one request to Wikipedia is in flight at once.
- `web_fallback_empty` is most of `web_fallback` over a month. Then it is
  asking and showing nothing, and the exposure is not being repaid.

Measured on 2026-10-12, about fifty requests: 0.4 to 1.1 seconds each on an
open connection, one of 3.7 seconds, and two that did not answer in 8.

## References

- [ADR-0003](0003-retrieval-grounded-answers-only.md),
  [ADR-0014](0014-tools-behind-mcp-and-government-web-results.md) and
  [ADR-0015](0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md).
- MediaWiki, "API:Etiquette",
  https://www.mediawiki.org/wiki/API:Etiquette, and the Wikimedia Foundation
  User-Agent Policy,
  https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy.
  Both are recorded in the code as read on 2026-10-09. They were not read
  again for this record.
- Wikipedia's `robots.txt`, https://en.wikipedia.org/robots.txt.
- The code: `apps/api/src/agrilok_api/tools/web_search.py`, and its tests in
  `apps/api/tests/test_web_fallback.py`.
