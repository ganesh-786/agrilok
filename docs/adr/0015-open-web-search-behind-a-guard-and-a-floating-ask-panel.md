# ADR-0015: Search the open web behind a guard, and ask from a floating panel

- **Status:** Proposed
- **Date:** 2026-10-09
- **Deciders:** @ganesh-786
- **Supersedes / Superseded by:** supersedes decision 3 of
  [ADR-0014](0014-tools-behind-mcp-and-government-web-results.md) ("Web
  results are government pages only") and its tool name. The rest of ADR-0014
  and all of [ADR-0003](0003-retrieval-grounded-answers-only.md) stay in
  force.

## Context

On 2026-10-09 the owner asked for three changes to Ask: make it a chat panel
that floats at the right of every page instead of a fifth tab; give every
question something, with a web result tagged as a web search and carrying a
score, and a library answer carrying its citations; and keep censored and
illegal things from being searched for at all.

Read literally, that request touches rule 1 (an answer comes only from
reviewed sources) and ADR-0014 (web results are government pages, and never
an answer). So four choices were put to the owner the same day, and these are
the answers given:

| Question | Answer |
|---|---|
| What does a web result look like? | A list of pages, as a search engine shows them. No model writes from them. |
| Which sites may be searched? | The open web, with safe search on and a blocklist. |
| How is the provider's score shown? | As "Match", in three bands with the percentage. |
| Where do answers come from? | The real API, with the demo notes as a fallback. |

The forces:

- **Rule 1 does not move.** The owner chose the list. Nothing is written from
  a web page and no model is shown one, exactly as in ADR-0014.
- **"Only authorities" gives way.** ADR-0014 kept the search on `gov.np`
  because a student must be able to check what they read against an
  authority, and it recorded that nobody knew how much of what students ask
  those sites cover. The owner now wants any question to get something.
  Opening the search means coaching blogs and aggregators will appear. That
  cost is taken on purpose and has to be visible on every result.
- **The score is not confidence.** The provider documents it as "the
  relevance score of the search result" and says "higher is better, but the
  ideal threshold depends on your use case", with "score > 0.7" as its
  example of a filter (API reference and search best practices, read
  2026-10-09). It says how well a page matches the words of the question. It
  says nothing about whether the page is right. Shown as "confidence", a
  student would read 87% as "87% likely to be correct".
- **The guard has to be exact.** ADR-0014's reason for fixed orchestration
  applies here with more weight: one maintainer, so what is blocked must be
  readable, testable and correctable. And this subject makes a careless guard
  harmful: sex ratio, sexing chicks, rapeseed, rat poison, weed control,
  lethal dose, spray gun, lumpy skin disease (LSD), anthrax, opium poppy as a
  crop and farmer suicide are all exam material.
- **The free tier.** A basic search is still one credit, and the model's
  ceiling of 400 requests a day is untouched only if no model is added to the
  path.
- **No search key on the development machine.** On 2026-10-09 the repository's
  `.env` held no `TAVILY_API_KEY`, so nothing in this record has been run
  against the live provider.
- **The phone.** A floating button shares a corner with the bottom
  navigation and the passing messages, and must not hide a control the
  keyboard has reached (WCAG 2.2, 2.4.11).

## Options considered

### Option A - Keep the search on `gov.np`, only move Ask into a panel

Changes nothing about what is found. The safest reading of the request, and
not what was asked for: most questions would still get no pages.

### Option B - Open the search and let a model write an answer from the pages

ADR-0003's Option B and ADR-0014's Option B again. Offered to the owner on
2026-10-09 and not chosen.

### Option C - Open the search, with a model deciding what may be searched

A classifier call before each search. It would read a question worded around
any list. It also costs a model call for every question against the daily
ceiling, gives verdicts that differ from run to run, and cannot be tested
exactly. Rejected for the reasons ADR-0014 rejected a model-driven agent.

### Option D - Open the search behind a fixed guard, shown as a marked list

The search covers the web. Code decides, from fixed lists, what is never sent
and what is never shown; the provider's own filter is asked for as well; every
page says what kind of site it is and how well it matches.

## Decision

Do Option D.

1. **The search covers the whole web, with government sites preferred.** The
   provider is asked to prefer `gov.np` without being limited to it, to boost
   results from Nepal, and always to apply its filter for adult and unsafe
   content. That filter is never dropped to make a search succeed: if the
   provider refuses the request, web results are unavailable.
2. **A question the guard stops is never sent.** The guard
   (`apps/api/src/agrilok_api/tools/web_guard.py`) is fixed lists with no
   model in it. Its kinds are: sexual content, sexual content involving a
   child, self-harm, weapons, drugs, violence against a person, breaking into
   accounts and forgery, and cheating in the exam. They follow the hazard list
   of MLCommons' AILuminate benchmark, cut down to what words alone can
   recognise, plus one of this product's own. A single word blocks only where
   it has no innocent use; everything else needs the words that make it a
   request to do harm. The whole question is judged, not only the part kept as
   search words. The tool checks, and so does the orchestrator before it
   starts a search.
3. **A stopped question is still asked of the library**, which holds only
   reviewed documents. If the library refuses, the response says the web was
   not searched and which kind of request it was, whether or not a search key
   is set, and nothing offers to search for it: no pages and no search link.
4. **Every page is checked on arrival, again when it is read from the store,
   and its address again in the browser.** It is kept only if it is a plain
   `https` page on a public host, the host is not one the guard refuses, and
   its title and extract do not describe explicit material.
5. **Every page says what it is.** "Government site" for a host under
   `gov.np`, "Other website" for any other, decided from the address by the
   API and again by the browser, never taken from what a response claims.
6. **Every page says how well it matches, and what that means.** The
   provider's score is kept as a number from 0 to 1 and named in one place: High
   from 0.7, Medium from 0.4, Low below. A page scored Low is not shown
   (amended 2026-10-12, see "First run with a search key"). It is shown as
   "Match: High · 82%",
   in ink and never in the green that means checked, under a line saying it is
   the search service's score for how closely the page fits the question and
   not a check that the page is correct. The word "confidence" is not used. A
   page that came with no score is shown with no match.
7. **Pages are ordered by band, then government first, then score.** An
   authority leads among pages that match about equally and is never lifted
   above a page that matches much better.
8. **Web results are still never an answer.** ADR-0014's decision 4 stands
   word for word. The provider can write an answer of its own and is never
   asked to.
9. **Ask is a button and a panel, not a tab.** Four destinations remain. The
   button floats in the bottom right corner of every study page, above the
   bottom navigation on a phone. The panel is the whole screen and modal on a
   phone, and a window in the corner that is not modal from 640px, so a
   student can keep reading what they are asking about. Escape closes it from
   anywhere and the focus returns to the button. Without script the button is
   a link to the Ask page, which is the same conversation with a form that
   posts.
10. **The web app asks the real API, from its own server.** If the API cannot
    be reached, the prototype's demo notes answer and the reply says so. In
    that mode the web is not searched and no search link is offered, because
    only the API can judge whether a question may be searched for.
11. **The conversation is kept in the tab.** What was asked and what came back
    stay in the browser's session storage, one conversation per exam, at most
    20 turns, until the tab is closed or the student clears it.
12. **A written question is no longer narrowed to a topic.** The API has no
    such setting, and a control that claimed to do it would be untrue.

The tool is renamed `search_web`. Nothing calls it by its old name: ADR-0014's
code was not yet merged.

## Consequences

### Good

- ADR-0003 is intact. The answer path is not touched, so the golden set
  cannot move.
- A refused student now almost always has something to read, and can tell at
  a glance which pages are a government's and which are not.
- What is never searched for is one file that can be read, with a test for
  each kind and a list of real questions that must never be stopped.
- A stopped question costs no search and is never sent to the third party.
- Ask is reachable from every page without leaving it.

### Bad

- **Pages nobody vetted, from sites that are not authorities, are now shown
  in the app.** Marked, and never an answer, but there. This is what ADR-0014
  refused to do.
- **The guard is a word list.** It does not read a request worded around it,
  it knows standard words and not slang, and its Nepali and romanised Nepali
  entries are a first pass that a native speaker has not read. It is one
  layer of three and the narrowest.
- **It will sometimes stop an innocent question.** The web is then not
  searched for that question, though the library still is. The message tells
  the student to ask it in other words.
- **Hate, defamation and privacy are not in the list.** No word list tells a
  question about them from an instance of them. They rest on the provider's
  filter alone.
- **Nothing here has met the live provider.** The request fields are from its
  documentation as read on 2026-10-09. If it refuses one of them, every
  search is unavailable until the request is corrected; that is logged as an
  error naming the cause.
- **The two cuts are a judgement.** 0.7 is the provider's own example; 0.4 is
  this project's and has been measured against nothing.
- **The self-harm message carries a phone number.** 1166, Nepal's national
  suicide prevention helpline, read on a United Nations Nepal page dated
  2023-08-07. A number can change and nothing checks it.
- **The Ask button covers a corner of the page on a phone**, and a passing
  message can sit over the lower edge of an open panel on a laptop for the
  seconds it lasts.
- **Two engines sit behind one question box.** When the API is down the
  answer is a demo answer. It is labelled, and it is still a second thing to
  keep working.
- **The conversation is held in the browser**, in the tab's own storage,
  until the tab closes.
- **Topic scope is gone from Ask.** A topic page's "Ask about this topic"
  still opens Ask and aims the tools at the topic, but a written question is
  about the whole exam.

### Neutral

- The panel was checked in a desktop browser and an emulated phone. The
  on-screen keyboard of a real phone, and a screen reader, were not.
- The fallback search link stays limited to `gov.np` at a search engine.
- A second provider, or a list of named sites to prefer beyond `gov.np`, is a
  new decision each time.
- Adding a kind to the guard, or a word to one, is a pull request with its
  test.

## Verification

This decision is wrong if any of these is observed:

- A page on a refused host, an address that is not a public `https` page, or
  a page that describes itself as explicit is shown. That is a blocking bug.
- A stopped question is found in `web_searches`, or reaches the provider.
- A web page reaches a prompt, or is stored or shown as part of an answer.
- The golden set changes in any tier with web search switched on.
- `web_search_blocked` counts more than about one new question in fifty over
  a month. The kinds are counted separately
  (`web_search_blocked_<kind>`), so the list at fault can be found. Then the
  guard is stopping real questions.
- `web_pages_government` is under one page in ten of all pages shown over a
  month. Then the preference for `gov.np` is doing nothing, and the block is
  a list of other people's sites.
- In a usability round, students say a high match means the page is right.

To be done on the first run with a search key, and recorded here:

- Ask one question the library cannot answer and confirm pages come back and
  the log holds no "rejected the request" line.
- Confirm at least one page that is not on `gov.np` appears, and that the
  filter for unsafe content is accepted on the plan in use.
- Note the scores of a few dozen real results and revisit the two cuts.

### First run with a search key, 2026-10-12

Seven searches were sent: one through the application for "what is agronomy
on this phase", and six for study questions in English and Nepali.

- Every request was accepted. `safe_search`, `include_domains_mode`,
  `country` and `exclude_domains` were not refused on the plan in use, and the
  log holds no "rejected the request" line.
- Pages outside `gov.np` came back, `en.wikipedia.org` and `britannica.com`
  among them.
- A search took 1.5 to 5.8 seconds.
- The six study questions returned 60 results. Judged by title alone, 13 of
  them scored under 0.4: nine were catalogue records, annual reports or
  another subject, and four read as on the subject, three of those for the
  one question whose scores were poor throughout (the dose of urea for rice,
  where a page on goat diets scored 0.40 and "Nutrient management in rice"
  0.14). From 0.4 to 0.7 they were mixed. From 0.7 up nearly all were on the
  subject. The score is a useful signal and not a reliable one.
- Extracts ran to 1,500 characters before the cut at 600, and two pages from
  one site came back for six of the seven questions.

The owner asked the same day for less text under a refusal. Decision 6 is
amended:

- **A page scored under Medium is not shown.** That gives up the occasional
  useful page for a list that is not padded with weak ones.
- Only the best page from each site is kept.
- An extract is a line or two: 220 characters, cut at the end of a sentence
  where one ends in reach.
- The first three pages are shown and any others wait behind one control.

For the question above that is 2 pages and 367 characters where it was 5
pages and 1,417.

Still open after this run:

- `facebook.com`, `youtube.com`, `scribd.com` and `slideshare.net` were among
  the pages scored High. Whether a study app shows them is not decided.
- The two pages left for "what is agronomy on this phase" match its words and
  do not explain agronomy. The same search for "what is agronomy" returned
  Wikipedia and Britannica at 0.85 and above. Showing fewer pages does not
  make a search for the wrong words find the right ones.
- These are seven searches on one day. The cuts are still a judgement.

## References

- [ADR-0003](0003-retrieval-grounded-answers-only.md) and
  [ADR-0014](0014-tools-behind-mcp-and-government-web-results.md).
- Tavily search API reference, for `safe_search`, `include_domains_mode`,
  `country`, `exclude_domains` and `score`,
  https://docs.tavily.com/documentation/api-reference/endpoint/search, and its
  search best practices,
  https://docs.tavily.com/documentation/best-practices/best-practices-search
  (both read 2026-10-09).
- Ghosh and others, "AILuminate: Introducing v1.0 of the AI Risk and
  Reliability Benchmark from MLCommons", https://arxiv.org/abs/2503.05731
  (abstract page read 2026-10-09), for the twelve hazard categories.
- W3C, "Understanding Success Criterion 2.4.11: Focus Not Obscured
  (Minimum)", https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html
- W3C WAI-ARIA Authoring Practices, "Dialog (Modal) Pattern",
  https://www.w3.org/WAI/ARIA/apg/patterns/dialog-modal/
- MDN, "ARIA: log role",
  https://developer.mozilla.org/en-US/docs/Web/Accessibility/ARIA/Reference/Roles/log_role
- United Nations Nepal, "Nepal's National Suicide Prevention Helpline Service
  helping save lives", 2023-08-07, https://nepal.un.org/en/node/241003, for
  the number 1166.
