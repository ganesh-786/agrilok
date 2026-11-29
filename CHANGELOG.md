# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Because this project ships study content as well as code, changes are recorded
in two groups where relevant:

- **Code** for application, pipeline and tooling changes.
- **Content & sources** for additions or corrections to study material, the
  source whitelist, or the golden set. A corrected fact is a user-visible change
  and belongs here.

## [Unreleased]

### Added
- Repository scaffolding: monorepo layout, dual licensing (MIT for code,
  CC BY-SA 4.0 for content), NOTICE covering government source material.
- Contributor governance: CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, SUPPORT.
- GitHub templates for pull requests and for bug, feature, content-error and
  source-request issues; CODEOWNERS; Dependabot.
- CI workflow skeleton, CodeQL analysis, scheduled-crawl workflow scaffold, and
  a golden-set evaluation workflow scaffold.
- Architecture decision records 0001 to 0006 covering the foundational choices.
- Git workflow rules: no pushes to `main`, no AI or tool attribution in commits
  or pull requests, and a fixed four-section pull request format.
- `.githooks/` with `pre-push` and `commit-msg` hooks enforcing those rules
  locally. Enable with `git config core.hooksPath .githooks`.
- The Phase 1 MVP. It runs locally or against hosted Postgres; nothing is
  deployed yet.
  - Schema: eight forward-only migrations on Postgres with pgvector. The
    constraints refuse a third exam level, content marked `verified` without
    a named reviewer, admission without a named person, OCR text admitted
    without a PDF comparison, and an answer without citations.
  - Ingestion (`agrilok-ingest`): imports the Phase 0 corpus as queued and
    recomputes every checksum from the raw PDF. Nothing is retrievable until
    a named person admits it ([ADR-0012](docs/adr/0012-admission-gate-before-serving.md)).
    Rejecting a document withdraws every cached answer that cites it.
  - Retrieval: pgvector similarity plus a BM25 term index in plain Postgres,
    with level, province and service group filtered inside the SQL
    ([ADR-0013](docs/adr/0013-keyword-retrieval-as-a-bm25-term-index.md)).
  - Answers are written only from fenced source text and pass a
    deterministic support check before they are shown
    ([ADR-0008](docs/adr/0008-generation-model-tier.md)). When the sources do
    not support an answer, the student sees an honest refusal.
  - An answer cache, exact and near duplicate, and a quota governor that
    keeps live model calls under a daily ceiling set below the free quota
    ([ADR-0004](docs/adr/0004-cache-first-serving.md)).
  - API (FastAPI): the library, keyword search, and answers with numbered
    citations and fetch dates. Logs carry no question, query string or IP
    address.
  - Web app (Next.js PWA): Nepali first with English one tap away, syllabi
    by level and province, search, cited answers with their review state,
    and offline reading. Enter asks and Shift + Enter starts a new line.
  - Crawler: one polite spider per whitelisted source, robots.txt always
    obeyed, dry run by default. It has never run against a live site.
  - Evaluation: the golden set runs through the same pipeline students use,
    and a gate fails the run on any regression.
  - `node scripts/dev.mjs` starts the API and the web app with one command.
  - Container images for the API and the web app.
- A next step when Ask does not answer: one link that opens a web search
  limited to Nepal's government sites (`gov.np`) in the student's own browser.
  agrilok fetches and reads none of it, the block says the search engine
  receives the question, and it is never offered for a question refused for
  personal details. It works without JavaScript.
- `agrilok-ingest gaps` lists the questions the library could not answer, most
  asked first, from the refusals already stored, to choose the next official
  document to add. It records nothing new and is not served by the API.
- Tools behind the Model Context Protocol
  ([ADR-0014](docs/adr/0014-tools-behind-mcp-and-government-web-results.md)).
  The reviewed library, a search of government sites and a calculator are
  tools on one MCP server inside the API, and the same server runs by itself
  over stdio (`python -m agrilok_api.tools`) for any other MCP client. Fixed
  code, not a model, decides which tools run.
- Government pages beside a refusal. A new question goes to the library and to
  a search of `gov.np` at the same moment. If the library answers, the web
  result is discarded. If it does not, the pages are shown under the refusal
  as pages to read, never as an answer, and no model sees them. A question
  that carries a phone number or an email reaches neither. Needs
  `TAVILY_API_KEY`; without it the search is off and the web app offers its
  search link. A daily ceiling (`WEB_SEARCH_MAX_PER_DAY`, default 30) keeps it
  inside the provider's free allowance, and results are stored for seven days.
- Migrations 0009 (`web_searches`, the store of pages found) and 0010 (a third
  quota kind, `web_search`).
- The web search covers the whole web, behind a guard
  ([ADR-0015](docs/adr/0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md)).
  Government sites are preferred and the provider's filter for unsafe content
  is always on. Each page is marked as a government site or another website
  and carries a match (High, Medium or Low, with the percentage): the search
  service's score for how closely it fits the question, never a check that
  it is correct. A question that asks for explicit, violent or illegal
  material, for a way to harm oneself or for a way to cheat in the exam is
  never sent; the library is still asked and the reply says why the web was
  not. The guard is fixed word lists, not a model. The request to the
  provider has not been run against the live service yet. The tool is now
  `search_web`.
- Ask is a button in the bottom right corner of every study page and a panel
  that opens from it, in place of the fifth tab. The panel is the whole
  screen on a phone and a window in the corner from a tablet up. Without
  JavaScript the button is a link to the Ask page, which holds the same
  conversation and a form that posts.
- A written question is asked of the real API, from the web server. When the
  API cannot be reached the prototype's demo notes answer and the reply says
  so; the web is not searched in that mode.
- The conversation is kept in the tab (session storage), one per exam, and
  can be cleared.
- The browser tests start a stand-in for the API
  (`apps/web/tests/fixtures/api-stub.mjs`), so they never spend the model
  quota or the search allowance. `E2E_PORT` and `E2E_SERVER=start` run them
  beside a development server that is already up.
- "Keep my progress": an optional anonymous account that holds a copy of the
  browser's progress and finished mock tests, off until it is turned on
  ([ADR-0017](docs/adr/0017-keep-progress-with-an-optional-anonymous-account.md)).
  Migration 0011 holds the tables and their row-level security.
- A commission's own notice board on Updates, and a crawler for it.
  `scripts/bundle_notices.py` copies the notices that can be shown into the API.
- Practice questions drafted from admitted sources and checked by code
  ([ADR-0018](docs/adr/0018-draft-practice-questions-only-from-admitted-sources.md)),
  mock test history, and a page for real past papers.
- `agrilok-ingest answers recheck` replays the current support check on cached
  answers, with no model call, and can retire those it now withholds.
- Deployment on Vercel: both parts as Services in one project
  ([docs/deployment.md](docs/deployment.md)). Not deployed yet.

### Changed
- Four destinations instead of five: Home, Syllabus, Practice, Updates.
- A written question is no longer narrowed to a topic. The API has no such
  setting.
- The demo fallback no longer offers the search link: only the API can judge
  whether a question may be searched for.
- A calculator on the tool server: exact decimal arithmetic that is parsed and
  never evaluated, the score of an objective paper, and time per question. It
  knows no formula or conversion factor, and is not in the student interface
  yet.
- Architecture decision records 0010 to 0013.
- `.env.example` sections for Supabase (hosted Postgres) and Upstash Redis,
  with the setup steps. No code reads the Redis setting yet.
- Every question's stages are timed and its model tokens counted, as counts
  per day with no question text. `GET /v1/status` reports them, and a
  golden-set run reports time per stage alongside right and wrong.
- `python -m evaluation.recall` measures retrieval by itself: whether the
  chunk that holds an answer is found, and how high. Its labels are in
  `data/golden-set/retrieval-labels.yaml`; 7 of the 12 answerable questions
  are labelled so far.
- `agrilok-ingest tokens` counts each chunk's real tokens against the
  embedding model's input limit.

### Changed
- CI builds, lints, type checks and tests every component against a pgvector
  Postgres service. The evaluation workflow runs the golden set when its
  secrets are configured, and warns that a person must check by hand when
  they are not.
- Setup needs uv and Node 24. Postgres comes embedded for development.
- The student app is rebuilt around one exam at a time. A student chooses a
  level, commission and service group once, and Home, Syllabus, Practice,
  Updates and Ask all belong to that exam. It runs on labelled demo content
  until the API is connected; the syllabus structure, marks and rules come
  from the two Lumbini syllabi. See `docs/student-experience.md`.
  - The exam is named and changed in one bar, which steps aside while
    scrolling down. Level 4 and Level 7 each have their own action colour.
  - Practice keeps progress on the device, brings mistakes back after 1, 3, 7
    and 14 days, and shows progress per subject.
  - A change of exam is confirmed by a message that leaves by itself.
  - Browser tests (`npm run test:e2e`) cover navigation, changing exam,
    reflow in both languages and themes, and the service worker.
- A question has one time budget, `ASK_DEADLINE_SECONDS` (150). Waiting for a
  request slot, every attempt and every retry draw on it, and when it runs out
  the question ends as "unavailable" and is not stored. Five attempts of 90
  seconds were allowed before, past the web server's own 180.
- Statements that do not depend on each other go to the database together. A
  cached answer waits on the database about half as often as before, and a new
  one about a third less (`docs/evaluation.md`).
- Embedding and generation each have their own per-minute ceiling.
  `GEMINI_MAX_EMBED_REQUESTS_PER_MINUTE` sets the embedding one; unset, it is
  the same as `GEMINI_MAX_REQUESTS_PER_MINUTE`.

- On a deployed site, Ask says to try again when the answer service is down
  and keeps the question in the box. The demo notes answer in development only.
- The web server is pinned to Node 24.

### Security
- The API refuses a request body over 1 MiB before reading it. One 300 MB
  request took the process from 89 MB to 989 MB; it now peaks at 83 MB.
- In production Ask and the account routes need the internal token, the API
  schema is hidden, and a fresh answer has its own smaller limit.
- One client address can make 3 anonymous accounts an hour and 10 a day.
  Vercel's address header is believed only on Vercel.
- The web server sends HSTS from production builds.
- Updated certifi, twisted, filelock, brotli and aiohttp.

### Removed
- From the student pages, while they run on demo content: the live search
  page, and live answers in Ask. A written question is answered from the
  syllabus and the demo study notes, or refused. The API, the pipeline and the
  stored answer and document pages are unchanged, and the live path returns
  when the API is connected.
- Lite mode. It hid photographs for a browser asking to save data; the app now
  serves each photograph at the size the screen needs.

### Fixed
- An answer could give a numbered provision a name its source never gives: one
  called Article 16 "Right to live with dignity" from a list of bare article
  numbers. The support check now requires the name in the source.
- The support check could not see dotted numbers such as 5.1, so correct answers
  that named a section were withheld. A wrong section number is still refused.
  With both changes the golden set passes its gate live (2026-11-29): 13 of 13
  and 20 of 20, where the old check gave 12 of 13 on the same answers.
- "Delete the kept copy" could be undone by a save already on its way. A deleted
  account now refuses every later write (migration 0012).
- The first request after a host froze the API failed, because the pool handed
  out a connection that had died. One idle for over five seconds is checked.
- The service worker kept every file under `/_next/static` for ever. A browser
  that had opened a production build on `localhost` then drew later
  development pages with an old stylesheet and old scripts. It now keeps only
  files the server marks immutable, and a browser left in that state heals on
  its next visit.
- Library reads from the web server have a five second budget, so a stalled
  API can no longer hold a page or the language switch for two minutes.
- Ctrl+C while `node scripts/dev.mjs` was still setting up printed a Python
  traceback and "Migrations failed", although nothing had failed. It now stops
  the step in progress, says the start was interrupted, and exits with status
  130. A migration that was still running is rolled back.
- `agrilok-db migrate` waited up to 130 seconds per address, in silence, for a
  database that did not answer, then ended in a traceback. It now gives up
  after 15 seconds with a message naming the host. `PGCONNECT_TIMEOUT`, or
  `connect_timeout` in the URL, sets a longer wait.
- Every new question waited six seconds between its embedding and its
  generation, with nobody else in the queue, because requests to the model
  were spaced 60 / 10 seconds apart. The ceiling now limits how many start in
  a minute and does not space them.
- Connections to the model, the web search and Wikipedia were closed after
  five idle seconds, so nearly every question opened new ones. They are kept
  for 60 seconds. Measured on 2026-10-12: a request on a kept connection took
  100 to 180 ms to the model against 415 to 640 ms on a new one.
- With no search key, a question with one word that is not about its subject
  got no page: "what is agronomy on this phase" found nothing, because
  Wikipedia was asked for pages with every word. When that names no page it is
  now asked once more for pages with any of the words, and the same rule
  decides what is shown. Both requests share the one wait a search is allowed.
  Results stored before this are not served.
- Old rows of stored web searches were cleared out with every search, a trip
  to the database that every student waited for. They are cleared once an
  hour.
- Too much text followed a refusal. With a search key set, one question
  brought five pages and 1,417 characters, three of the pages weak matches and
  one a 600 character passage on another subject. A page the search scored
  under Medium is no longer shown, one page is kept from each site, an extract
  is a line or two, and the first three pages are shown with the rest behind
  one control. The same question now brings 2 pages and 367 characters. The
  first run against the live search is recorded in
  [ADR-0015](docs/adr/0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md).
- When the web is searched for a question, one line in the log says how long
  the library and the search each took, and how much of the search ran on
  after the library had answered. It does not hold the question.

### Content & sources
- `ppsc-lumbini` is whitelisted for its notice board only, and one of its
  notices is bundled.
- 44 Level 4 general knowledge questions drafted from the Constitution, all
  AI-assisted and pending review.
- The golden set moved to `data/golden-set`: 13 pipeline smoke tests, 20 real
  Level 4 past-paper questions and 4 unverified model questions, with a
  baseline of 13 of 13 and 20 of 20 on the gated tiers.
- Common questions to pre-generate answers for, in
  `data/pregenerate/common-questions.yaml`.

### Notes
- Phase 1 is under way; its exit conditions are in
  [docs/roadmap.md](docs/roadmap.md). Open before any student relies on it: an
  answer can say more than the claims the support check verifies. No real
  Level 7 past paper is in the golden set yet, and no document is `verified`.

[Unreleased]: https://github.com/ganesh-786/agrilok/commits/main
