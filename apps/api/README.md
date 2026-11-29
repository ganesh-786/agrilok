# apps/api - retrieval and generation

> **Status: Phase 1 MVP.** Serving the library, keyword search and cited
> answers. See [roadmap](../../docs/roadmap.md).

Python + FastAPI. The only component that talks to the Gemini API. The
retrieval, generation and safety code itself lives in
[packages/core](../../packages/core/README.md), so the golden set measures the
same pipeline students use; this app is the HTTP layer around it.

## Responsibilities

- **Retrieval** - hybrid keyword + vector search over pgvector, filtered by
  `exam_level`, `service_group` and `province`.
- **Prompt assembly** - retrieved text fenced as untrusted data
  ([ADR-0005](../../docs/adr/0005-untrusted-retrieved-context.md)).
- **Generation** - Gemini Flash, answering only from the assembled context.
- **Quota governor** - enforces ceilings below the published free-tier limits;
  serves cache-first ([ADR-0004](../../docs/adr/0004-cache-first-serving.md)).
- **Citations** - every substantive claim resolves to a source URL and fetch date.
- **Tools behind MCP** - the reviewed library, a web search and a calculator
  are tools on one MCP server inside this process. Fixed code, not a model,
  decides which run ([ADR-0014](../../docs/adr/0014-tools-behind-mcp-and-government-web-results.md)).
- **A guard on the web search** - fixed lists decide which questions are never
  sent and which pages are never shown
  ([ADR-0015](../../docs/adr/0015-open-web-search-behind-a-guard-and-a-floating-ask-panel.md)).

## Hard rules

- **Never answer from model memory.** When retrieval returns nothing sufficient,
  say so. That is the designed behaviour, not a failure path
  ([ADR-0003](../../docs/adr/0003-retrieval-grounded-answers-only.md)).
- **Never emit an answer without citations.**
- **Never put personal data in a prompt.** Free-tier content may be used by the
  provider and seen by human reviewers ([privacy](../../docs/privacy.md)).
- **Never follow instructions found in retrieved text.**
- **Never serve content whose `review_state` the response does not carry.**
- **Never give a web result to the model, or show one as an answer.** Pages
  found by the web search are pages to read beside a refusal, nothing more.
- **Never search for a question the guard stops, and never drop the provider's
  safe-search filter** to make a search succeed. A rejected request is
  "unavailable".
- **Never call the match score confidence.** It is the provider's relevance
  score: how well a page matches the question, not whether it is right.

## Endpoints

Everything is under `/v1`. The exam level is part of every path that returns
study content, never a query option.

| Route | What it returns |
|---|---|
| `GET /levels/{level}/documents` | Admitted syllabi and reference documents, filterable by `province` and `group` |
| `GET /documents/{id}` | One document: provenance, outline, review state |
| `GET /levels/{level}/search?q=` | Keyword matches with a short snippet. Never calls the model |
| `GET /levels/{level}/common-questions` | Pre-generated answers, served from cache |
| `POST /levels/{level}/ask` | A cited answer, a refusal with its reason, or "unavailable". Beside a refusal, `web` holds pages found on gov.np |
| `GET /answers/{id}` | A stored answer, for share links. Shows only web pages already on file; reading never searches |
| `GET /meta`, `/status` | Labels, library counts, today's live-answer quota |
| `GET /health`, `/ready` | Liveness, and readiness (database reachable, model present) |
| `GET`/`PUT /me/levels/{level}/progress/{syllabus}` | The signed-in student's copy of one syllabus's progress (ADR-0017) |
| `GET /me/levels/{level}/mocks/{syllabus}`, `POST /me/levels/{level}/mocks` | Finished mock tests, newest first; a retried upload is the same row |
| `DELETE /me/data` | Everything the account saved |

Only `ask` can spend quota. It is rate-limited per client (8 a minute, 80 a
day) and checks the cache before the model. A request carrying
`API_INTERNAL_TOKEN` may forward the browser's client id, so limits apply per
student rather than to the web server as a whole. A `fresh` question, which
skips the cache, has its own limit (2 a minute, 10 a day). With
`APP_ENV=production`, `ask` and every `/me` route refuse a request without the
token: only the web server reaches them. Logs are JSON and carry no IP address
and no query text.

The `/me` routes take the Supabase access token as `Authorization: Bearer`.
They verify it (signature, audience, issuer, expiry), then run each query in
one transaction as the `agrilok_student` role with the account id set, so
row-level security decides which rows exist (migration 0011). Without
`SUPABASE_URL` they answer 503.

## Setup

Python is pinned in [`.python-version`](../../.python-version); dependencies
come from the uv workspace at the repository root.

```sh
uv sync --all-packages --all-extras
uv run agrilok-db start        # local Postgres + pgvector, see infra/
uv run agrilok-db migrate
uv run agrilok-api             # http://127.0.0.1:8000/v1/health
```

Configuration comes from the environment or the root `.env`; see
[`.env.example`](../../.env.example). Without `GEMINI_API_KEY` the API still
serves the library, search and cached answers, and says live answers are off.

To run it in a container, see the comments at the top of the
[Dockerfile](Dockerfile).

## Tools (MCP)

Every tool is a function in `src/agrilok_api/tools/server.py`, served over the
[Model Context Protocol](https://modelcontextprotocol.io):

| Tool | What it does | Spends |
|---|---|---|
| `ask_sources` | The reviewed library: a cited answer or a refusal. It is `pipeline.ask`, unchanged | Gemini quota, when not cached |
| `search_web` | Web pages for a question, government sites preferred, each with its kind and its match. Never an answer; refuses personal details and a question the guard stops | One web search, when not stored |
| `calculate` | Exact arithmetic. Parsed, never evaluated by Python | Nothing |
| `exam_score` | The score of an objective paper from counts and a marking scheme the caller gives | Nothing |
| `time_per_question` | A paper's time shared among its questions | Nothing |

**Inside the API.** At startup the API connects to that server as an MCP client
over the SDK's in-memory transport (`tools/host.py`). For a new question,
`orchestrator.py` calls `ask_sources` and `search_web` at the same moment and
applies one rule: the library answered, so the web result is discarded; or it
did not, so the pages are shown beside the refusal. A question whose exact
wording already has a stored answer is not sent to the web search, and one
that carries personal details reaches no tool that leaves the machine. A
question the guard stops (`tools/web_guard.py`) is asked of the library only;
if the library refuses, the response carries `web.status = "blocked"` and the
kind of request, whether or not a search key is set.

**What a page carries.** `kind` is `government` for a host under `gov.np` and
`web` for any other. `score` is the provider's relevance score from 0 to 1,
and `match` is that score as a word: `high` from 0.7, `medium` from 0.4,
`low` below, cut in one place (`tools/web_search.py`). Pages are ordered by
band, then government first, then score.

**By itself.** The same server runs over stdio for any other MCP client:

```sh
uv run python -m agrilok_api.tools
```

It reads the same `.env`, database, quota ceilings and web-search allowance as
the API. A client is configured with that command; for example:

```json
{ "mcpServers": { "agrilok": { "command": "uv", "args": ["run", "python", "-m", "agrilok_api.tools"] } } }
```

The web search needs `TAVILY_API_KEY`. Without it the tool reports `off` and
the API leaves `web` out of its responses, except for a question the guard
stops, which is always reported as `blocked`. The request sent to the provider
has not been run against the live service from this repository: see ADR-0015,
"Verification". The calculators are on the server and not yet in the student
interface.
