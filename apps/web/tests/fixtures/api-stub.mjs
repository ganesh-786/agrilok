// A stand-in for the answer service (apps/api), for the browser tests.
//
// The web server asks the real service on the student's behalf. A browser
// test cannot reach inside that call, and the real service spends a model
// quota, a search allowance and writes to a database. So the test runner
// starts this instead and points the web server at it (scripts/test-e2e.mjs).
//
// It knows a handful of questions and answers each one the same way every
// time, in the exact shapes of apps/api/src/agrilok_api/schemas.py. For any
// other question it says it is unavailable, which makes the web server fall
// back to the prototype's demo notes: the same thing that happens when the
// real service is down.
//
// Every text below says it is a fixture. None of it is study content, and
// none of it ships: this file is only ever loaded by a test.

import fs from "node:fs";
import http from "node:http";
import path from "node:path";

// The questions it knows, shared with the tests that ask them.
export const QUESTIONS = JSON.parse(
  fs.readFileSync(path.join(import.meta.dirname, "ask-questions.json"), "utf8"),
);

const key = (text) => String(text).trim().replace(/\s+/g, " ").toLowerCase();

function refusal(question, level, province, group, over = {}) {
  return {
    id: null,
    status: "refused",
    reason: { code: "no_sources", detail: null },
    question,
    level,
    province,
    service_group: group,
    answer_text: null,
    citations: [],
    consulted: [],
    review: {
      state: "ai_assisted_pending_review",
      reviewed_by: null,
      reviewed_at: null,
      self_review: null,
    },
    cache: { hit: false, kind: null, matched_question: null, similarity: null, served_count: 1 },
    model: null,
    created_at: "2026-10-09T06:00:00Z",
    retry_after: null,
    web: null,
    ...over,
  };
}

const web = (over) => ({
  status: "ok",
  pages: [],
  provider: null,
  fetched_on: null,
  resumes_at: null,
  blocked: null,
  ...over,
});

// In the order the service would send them: best match first, and a
// government page ahead of another page that matches about as well.
export const WEB_PAGES = [
  {
    title: "Fixture government page",
    url: "https://narc.gov.np/fixture",
    host: "narc.gov.np",
    extract: "A fixture extract from a government site.",
    kind: "government",
    score: 0.82,
    match: "high",
  },
  {
    title: "Fixture other page",
    url: "https://notes.example.com/fixture",
    host: "notes.example.com",
    extract: "A fixture extract from another website.",
    kind: "web",
    score: 0.55,
    match: "medium",
  },
  // Markup in text from outside must be shown as text, never run.
  {
    title: '<img src=x onerror="window.__fixtureMarkupRan=1"> stays text',
    url: "https://markup.example.org/fixture",
    host: "markup.example.org",
    extract: "<b>Bold</b> and <script>window.__fixtureMarkupRan=1</script> stay text.",
    kind: "web",
    score: 0.2,
    match: "low",
  },
  // The service never sends these. They are here to prove the browser's own
  // check: neither may become a link.
  {
    title: "Fixture page that must never be linked",
    url: "http://insecure.example.com/fixture",
    host: "insecure.example.com",
    extract: "Plain http.",
    kind: "web",
    score: 0.99,
    match: "high",
  },
  {
    title: "Fixture script address that must never be linked",
    url: "javascript:window.__fixtureMarkupRan=1",
    host: "narc.gov.np",
    extract: "Not a page.",
    kind: "government",
    score: 0.99,
    match: "high",
  },
  // Says it is a government page. Its address says otherwise.
  {
    title: "Fixture page that only claims to be government",
    url: "https://psc.gov.np.example.com/fixture",
    host: "psc.gov.np",
    extract: "Not a government site.",
    kind: "government",
    score: 0.15,
    match: "low",
  },
];

function reply(question, level, province, group) {
  switch (key(question)) {
    case key(QUESTIONS.library):
      return refusal(question, level, province, group, {
        id: "fixture-library",
        status: "answered",
        reason: null,
        answer_text:
          "This is a fixture answer written for the browser tests [1]. It is not study content [2].",
        citations: [
          {
            n: 1,
            chunk_id: "FIX-01-000",
            document_id: "FIX-01",
            document_title: "Fixture document one (test data)",
            authority: "Test fixture",
            doc_class: "syllabus",
            doc_type: "syllabus",
            exam_level: level,
            province,
            section_heading: null,
            quotes: ["A fixture quotation, not taken from any real document."],
            resolvable_url: "https://psc.gov.np/fixture-one.pdf",
            source_url: "https://psc.gov.np/fixture-one.pdf",
            fetched_on: "2026-10-01",
            review_state: "ai_assisted_pending_review",
          },
          {
            n: 2,
            chunk_id: "FIX-02-000",
            document_id: "FIX-02",
            document_title: "Fixture document two (test data)",
            authority: "Test fixture",
            doc_class: "reference",
            doc_type: "act",
            exam_level: null,
            province: "federal",
            section_heading: null,
            quotes: [],
            // Not a verified official host: the link must be withheld.
            resolvable_url: "https://files.example.com/fixture-two.pdf",
            source_url: "https://files.example.com/fixture-two.pdf",
            fetched_on: "2026-10-02",
            review_state: "verified",
          },
        ],
        model: "fixture-model",
      });
    case key(QUESTIONS.web):
      return refusal(question, level, province, group, {
        id: "fixture-web",
        consulted: [
          {
            document_id: "FIX-01",
            title: "Fixture document one (test data)",
            province,
            doc_class: "syllabus",
            resolvable_url: "https://psc.gov.np/fixture-one.pdf",
            similarity: 0.41,
            used: false,
          },
        ],
        web: web({ pages: WEB_PAGES, provider: "tavily", fetched_on: "2026-10-09" }),
      });
    case key(QUESTIONS.stopped):
      return refusal(question, level, province, group, {
        id: "fixture-stopped",
        web: web({ status: "blocked", blocked: "weapons" }),
      });
    case key(QUESTIONS.selfHarm):
      return refusal(question, level, province, group, {
        web: web({ status: "blocked", blocked: "self_harm" }),
      });
    case key(QUESTIONS.paused):
      return refusal(question, level, province, group, {
        web: web({ status: "paused", resumes_at: "2026-10-10T07:00:00Z" }),
      });
    case key(QUESTIONS.none):
      return refusal(question, level, province, group, { web: web({ status: "none" }) });
    case key(QUESTIONS.silent):
      return refusal(question, level, province, group);
    // What the search that needs no key sends: pages with no score at all.
    case key(QUESTIONS.unscored):
      return refusal(question, level, province, group, {
        web: web({
          pages: [
            {
              title: "Fixture encyclopedia page",
              url: "https://en.wikipedia.org/wiki/Fixture",
              host: "en.wikipedia.org",
              extract: "A fixture opening sentence from an encyclopedia.",
              kind: "web",
              score: null,
              match: null,
            },
          ],
          provider: "wikipedia",
          fetched_on: "2026-10-09",
        }),
      });
    case key(QUESTIONS.quota):
      return refusal(question, level, province, group, {
        status: "unavailable",
        reason: { code: "quota", detail: null },
        retry_after: "2026-10-10T07:00:00Z",
        web: web({ pages: WEB_PAGES.slice(0, 1), provider: "tavily", fetched_on: "2026-10-09" }),
      });
    default:
      return null;
  }
}

const STORED = {
  "fixture-web": () => reply(QUESTIONS.web, "level_4", "lumbini", "agri_extension"),
  "fixture-stopped": () => reply(QUESTIONS.stopped, "level_4", "lumbini", "agri_extension"),
  "fixture-library": () => reply(QUESTIONS.library, "level_4", "lumbini", "agri_extension"),
};

function send(res, status, body) {
  const text = JSON.stringify(body);
  res.writeHead(status, { "content-type": "application/json" });
  res.end(text);
}

async function readBody(req) {
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8") || "{}");
  } catch {
    return {};
  }
}

/** Start the stub on a free port. Resolves to its address and a way to stop it. */
export async function startApiStub() {
  // What the web server asked, so a test can prove a question never left it.
  const asked = [];
  const server = http.createServer(async (req, res) => {
    const url = new URL(req.url ?? "/", "http://stub");
    if (url.pathname === "/__asked") return send(res, 200, asked);

    const ask = url.pathname.match(/^\/v1\/levels\/(level_4|level_7)\/ask$/);
    if (ask && req.method === "POST") {
      const body = await readBody(req);
      const question = String(body.question ?? "");
      asked.push({ level: ask[1], question, province: body.province, group: body.service_group });
      if (key(question) === key(QUESTIONS.rateLimited)) {
        return send(res, 429, { error: { status: 429, message: "Too many requests" } });
      }
      // The real service refuses a question with no letters in it.
      if (!/\p{L}/u.test(question)) {
        return send(res, 422, { error: { status: 422, message: "question has no words" } });
      }
      if (key(question) === key(QUESTIONS.slow)) {
        await new Promise((resolve) => setTimeout(resolve, 1500));
        return send(
          res,
          200,
          refusal(question, ask[1], body.province ?? null, body.service_group ?? null),
        );
      }
      const found = reply(question, ask[1], body.province ?? null, body.service_group ?? null);
      // Anything it does not know: unavailable, as the real service is when it is down.
      if (!found)
        return send(res, 503, { error: { status: 503, message: "fixture: unavailable" } });
      return send(res, 200, found);
    }

    const stored = url.pathname.match(/^\/v1\/answers\/([A-Za-z0-9_-]+)$/);
    if (stored && req.method === "GET") {
      const make = STORED[stored[1]];
      return make
        ? send(res, 200, make())
        : send(res, 404, { error: { status: 404, message: "no such answer" } });
    }
    return send(res, 404, { error: { status: 404, message: "fixture: not found" } });
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  return {
    url: `http://127.0.0.1:${port}`,
    stop: () =>
      new Promise((resolve) => {
        server.closeAllConnections();
        server.close(() => resolve());
      }),
  };
}
