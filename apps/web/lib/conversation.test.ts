import { describe, expect, it } from "vitest";

import { MAX_TURNS, isTurn, parseTurns } from "@/lib/client/conversation";

// The conversation is read back from the browser's own storage. That is still
// "from outside": it is drawn only if it has the shape the screen needs.

const apiTurn = (id: string, over: Record<string, unknown> = {}) => ({
  id,
  turn: {
    via: "api",
    result: {
      id: null,
      status: "refused",
      reason: { code: "no_sources", detail: null },
      question: `Question ${id}`,
      level: "level_4",
      province: "lumbini",
      service_group: "agri_extension",
      answer_text: null,
      citations: [],
      consulted: [],
      review: { state: "ai_assisted_pending_review" },
      cache: { hit: false, kind: null },
      web: null,
      ...over,
    },
  },
});

const demoTurn = (id: string, result: Record<string, unknown>) => ({
  id,
  turn: { via: "demo", result: { question: `Question ${id}`, ...result } },
});

describe("which stored turns are drawn", () => {
  it("keeps a reply from the service and a reply from the demo notes", () => {
    expect(isTurn(apiTurn("a"))).toBe(true);
    expect(isTurn(apiTurn("b", { web: { status: "ok", pages: [] } }))).toBe(true);
    expect(isTurn(demoTurn("c", { status: "unsupported", relatedTopicIds: [] }))).toBe(true);
    expect(isTurn(demoTurn("d", { status: "unavailable", reason: "quota" }))).toBe(true);
    expect(
      isTurn(
        demoTurn("e", {
          status: "answered",
          answer: { ne: "क", en: "a" },
          points: [],
          citations: [],
          relatedTopicIds: [],
        }),
      ),
    ).toBe(true);
  });

  it.each([
    ["nothing", null],
    ["text", "a turn"],
    ["a list", []],
    ["no id", { turn: apiTurn("a").turn }],
    ["an id that is not text", { ...apiTurn("a"), id: 7 }],
    ["no turn", { id: "a" }],
    ["an unknown sender", { id: "a", turn: { via: "model", result: { question: "q" } } }],
    ["no question", apiTurn("a", { question: undefined })],
    ["a status the screen has no words for", apiTurn("a", { status: "guessed" })],
    ["citations that are not a list", apiTurn("a", { citations: null })],
    ["consulted documents that are not a list", apiTurn("a", { consulted: "none" })],
    ["no review state", apiTurn("a", { review: null })],
    ["no cache record", apiTurn("a", { cache: undefined })],
    ["web results without a list of pages", apiTurn("a", { web: { status: "ok" } })],
    ["a demo answer with no points", demoTurn("a", { status: "answered", answer: {} })],
    ["a demo reply the screen has no words for", demoTurn("a", { status: "invalid" })],
  ])("drops %s", (_name, value) => {
    expect(isTurn(value)).toBe(false);
  });
});

describe("reading the stored conversation", () => {
  it("is empty for nothing, for text that is not JSON and for JSON that is not a list", () => {
    expect(parseTurns(null)).toEqual([]);
    expect(parseTurns("")).toEqual([]);
    expect(parseTurns("{not json")).toEqual([]);
    expect(parseTurns('{"id":"a"}')).toEqual([]);
    expect(parseTurns("null")).toEqual([]);
  });

  it("keeps the turns that can be drawn and drops the rest, in order", () => {
    const stored = JSON.stringify([apiTurn("a"), "junk", { id: "x" }, apiTurn("b")]);

    expect(parseTurns(stored).map((turn) => turn.id)).toEqual(["a", "b"]);
  });

  it("keeps only the most recent turns", () => {
    const many = Array.from({ length: MAX_TURNS + 5 }, (_, n) => apiTurn(`t${n}`));

    const kept = parseTurns(JSON.stringify(many));

    expect(kept).toHaveLength(MAX_TURNS);
    expect(kept[0]?.id).toBe("t5");
    expect(kept.at(-1)?.id).toBe(`t${MAX_TURNS + 4}`);
  });
});
