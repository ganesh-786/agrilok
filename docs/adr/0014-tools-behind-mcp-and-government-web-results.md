# ADR-0014: Put tools behind MCP, and show government web results when the library cannot answer

- **Status:** Proposed
- **Date:** 2026-10-08
- **Deciders:** @ganesh-786
- **Supersedes / Superseded by:** decision 3 below ("Web results are
  government pages only") and the name of the search tool are superseded by
  [ADR-0015](0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md).
  The rest stands. It leaves
  [ADR-0003](0003-retrieval-grounded-answers-only.md) in force and is written
  to stay inside it.

## Context

A refusal is the designed result when the library does not hold an answer
(ADR-0003). It is also most of what a student gets today. In the golden-set
run of 2026-10-08, 18 of the 20 real past-paper questions were refused,
correctly, because the library is 25 documents and most of them are syllabi.
A syllabus names a topic and does not explain it.

The cure is a larger library, and that is slow: every source is vetted,
approved, extracted and reviewed by one person. Until then a student who is
refused has nowhere to go inside the app. The owner tried a link that opens a
web search in a new tab and rejected it: the student should not have to leave.

The forces:

- **Rule 1 does not move.** Every answer the app writes comes only from
  retrieved, reviewed source text. A model writing from web pages is the
  fallback ADR-0003 rejected, for the reason it gave: it fires exactly when
  the library has no coverage, which is when a wrong answer is most likely.
- **Only authorities.** A student must be able to check what they read
  against an authority (docs/data-governance.md). The open web for Loksewa is
  mostly coaching blogs and PDF aggregators, which are excluded whatever their
  accuracy.
- **The free tier.** Checked on 2026-10-08: Gemini's "Grounding with Google
  Search" is not available on the free tier
  (ai.google.dev/gemini-api/docs/pricing). Google's Custom Search JSON API is
  reported closed to new customers and due to shut down on 2027-01-01
  (secondary sources only). Tavily's documentation gives 1,000 free API
  credits a month with no card, one credit for a basic search, and a setting
  that limits a search to named domains.
- **One maintainer.** Whatever is built has to be testable exactly, without a
  model deciding what runs.
- **More tools are coming.** Web search now, arithmetic now, others later.
  Each one wired by hand into the answer path is how a pipeline becomes
  impossible to reason about.

## Options considered

### Option A - Keep the link that opens a search in a new tab

Costs nothing and sends nothing until the student presses it. Rejected by the
owner on 2026-10-08: the student leaves the app to do the product's job.
Kept as the fallback when in-app results are not available.

### Option B - Let the model write an answer from web pages

Covers the most questions and reads best. It is ADR-0003's Option B with a
search in front of it. The text it writes is unreviewed, comes from pages
nobody vetted, and would be a third kind of content beside the two review
states. Rejected.

### Option C - A model-driven agent that chooses its tools

The model decides whether to search the library, search the web or calculate,
in a loop. This is the usual shape of an MCP host. It costs two to four model
calls a question against a ceiling of 400 a day, the path taken differs from
run to run, and the golden set could no longer say what was tested. Rejected.

### Option D - Fixed orchestration, tools behind MCP, web results quoted and never written

The API is the MCP host. For a new question it calls two tools at the same
moment: the reviewed library (the existing pipeline, unchanged) and a search
of government sites. Code, not a model, applies one rule: if the library
answered, the web result is discarded; if it did not, the web result is shown
beside the refusal as a list of pages, each with its title, its address and
the extract the search returned. No model reads or rewrites any of it.

## Decision

Do Option D.

1. **Tools live on one MCP server**, built with the official Python SDK and
   run inside the API process over the SDK's in-memory transport, so there is
   still one thing to deploy. The same server starts by itself over stdio
   (`python -m agrilok_api.tools`) for any other MCP client. The tools:
   - `ask_sources`: the reviewed library. It is `pipeline.ask`, unchanged,
     returning what the API already returns.
   - `search_government_web`: pages on `gov.np` for a question.
   - `calculate`, `exam_score` and `time_per_question`: arithmetic, the
     score of an objective paper, and a paper's time shared among its
     questions, all from figures the caller supplies. No agronomy formula or
     conversion factor: each of those is a study fact and needs a cited
     official source first.
2. **The library and the web are searched at the same time** for a new
   question. A question whose exact wording already has a stored answer is
   not sent to the web search: its result would only be discarded.
3. **Web results are government pages only.** The search is limited to
   `gov.np`, and every result is checked again on arrival: `https`, and a host
   under `gov.np`, or it is dropped.
4. **Web results are never an answer.** They are shown as pages to read,
   labelled as government sites that agrilok has not reviewed. They carry no
   review state because they are not agrilok's content. The model is never
   shown them.
5. **A question with personal details reaches no tool** that leaves the
   machine. The check runs before the web search is started.
6. **The budget is a daily ceiling** (`WEB_SEARCH_MAX_PER_DAY`, default 30)
   in the same governor as the model's quota, set so a month stays under the
   provider's free allowance. Results are stored for
   `WEB_SEARCH_CACHE_DAYS` (default 7) so a repeated question costs nothing.
   When the ceiling is reached, or the provider fails, the student is told
   web results are paused and is offered the search link from Option A.
7. **Reading a stored answer never spends a search.** It shows web results
   only if they are already stored.

## Consequences

### Good

- ADR-0003 is intact. Nothing the app writes comes from outside the reviewed
  library, and the answer path (retrieval, prompt, generation, support check)
  is not touched by this change.
- A refused student has something to read without leaving, from authorities
  only.
- A new tool is one function on the server. The answer path does not grow.
- What runs for a question is decided by code and can be tested exactly.
- The reviewed library becomes usable from any MCP client, with its
  citations and its refusals.

### Bad

- **Every new question is sent to a third party**, including the ones the
  library goes on to answer. Tavily's terms, as read on 2026-10-08, allow it
  to retain what customers send and to use it to improve its services and
  train models. That is the same exposure as the free Gemini tier, and it is
  why the personal-details check comes first. It has to be said plainly in
  the privacy page.
- **About 30 new questions a day** get web results on the free allowance.
  After that they pause until the next day.
- **The extract is the provider's**, not ours. Its documentation describes it
  as snippets ranked for the query. It is shown as what the search returned,
  never as a quotation agrilok has checked.
- **`gov.np` is wider than the source whitelist.** A result can be a page
  from a body nobody here has vetted, and it can be out of date. The label
  says it is not reviewed, and the link withholding rule for citations
  (verified hosts only) does not apply to these results.
- **How well the provider finds Nepali text on government sites is not
  known.** Many of those pages are scanned PDFs.
- **About ten new dependencies** arrive with the MCP SDK (all MIT, Apache-2.0,
  BSD-3-Clause or PSF; see NOTICE), and one more indirection sits between the
  API route and the pipeline.
- **The SDK implements protocol revision 2025-11-25.** The specification
  site's latest revision on 2026-10-08 is 2026-07-28. Nothing here depends on
  the difference, but the server is not a 2026-07-28 server.
- **The calculator is on the server and nowhere in the interface yet.** It is
  reachable by MCP clients. Showing it to students belongs with connecting
  the Ask form to the API.

### Neutral

- The study app's Ask form still answers from demo data. Web results appear
  in the API's response and on stored answer pages until that form is
  connected (PRODUCT.md, "State of the build").
- `agrilok-ingest gaps` stays the way to turn refusals into the next source
  request. Web results do not replace growing the library.
- A second provider, or a list of named bodies beyond `gov.np`, is a new
  decision each time.
- Web results are not tagged by exam level: the same question finds the same
  pages at Level 4 and at Level 7. They are not study content, so the rule
  that the two levels never mix does not reach them, and the library tool
  keeps enforcing it for everything that is.

## Verification

This decision is wrong if any of these is observed:

- The golden set changes in any tier with web search switched on. The answer
  path is unchanged, so it must not.
- A web result reaches a prompt, or is stored or shown as part of an answer.
- A result outside `gov.np`, or a question with personal details, is found in
  `web_searches`.
- The day's web searches exceed the ceiling, or a cached question spends one.
- Fewer than one refusal in five gets at least one result over a month. Then
  the provider does not index what students need and the cost in privacy is
  not being repaid.
- The in-process tool call adds more than a few milliseconds to a cached
  answer. Measured at introduction; see docs/system-design.md.

## References

- [ADR-0003](0003-retrieval-grounded-answers-only.md), Option B, and
  [ADR-0004](0004-cache-first-serving.md) on the quota governor.
- Model Context Protocol specification, https://modelcontextprotocol.io/specification/latest
- MCP Python SDK 1.30.0, https://github.com/modelcontextprotocol/python-sdk
- Anthropic, "Contextual Retrieval", on hybrid retrieval with a fixed pipeline,
  https://www.anthropic.com/news/contextual-retrieval
- Tavily search API reference and credits,
  https://docs.tavily.com/documentation/api-reference/endpoint/search and
  https://docs.tavily.com/documentation/api-credits
- Gemini API pricing, https://ai.google.dev/gemini-api/docs/pricing
- The golden-set run of 2026-10-08, recorded in pull request #35, for the
  18 of 20 figure.
