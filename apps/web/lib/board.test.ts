import { describe, expect, it } from "vitest";

import { parseBoards } from "./board";

// Synthetic rows shaped like the API's /v1/levels/{level}/notices reply, one
// rule each. They are test inputs and never reach a student.
const row = (overrides: Record<string, unknown> = {}) => ({
  id: "ppsc-lumbini:301",
  number: 301,
  title: "प्रदेश कृषि सेवा, सहायकस्तर चौथो तह",
  url: "https://ppsc.lumbini.gov.np/notice/301",
  pdf_url: "https://ppsc.lumbini.gov.np/media/notices/301.pdf",
  published_bs_printed: "मंसिर ४, २०८३",
  published_bs: "2083-08-04",
  kind: "vacancy",
  levels: ["level_4"],
  ...overrides,
});

const reply = (notices: unknown[], extra: Record<string, unknown> = {}) => ({
  level: "level_4",
  boards: [
    {
      province: "lumbini",
      board_url: "https://ppsc.lumbini.gov.np/notices",
      fetched_at: "2026-11-25T10:00:00+00:00",
      notices,
      ...extra,
    },
  ],
});

describe("parseBoards", () => {
  it("keeps a notice for the asked level and province, with its official links", () => {
    const board = parseBoards(reply([row()]), "level_4", "lumbini");
    expect(board).not.toBeNull();
    expect(board!.boardUrl).toBe("https://ppsc.lumbini.gov.np/notices");
    expect(board!.fetchedOn).toBe("2026-11-25");
    expect(board!.notices).toHaveLength(1);
    expect(board!.notices[0]).toMatchObject({
      url: "https://ppsc.lumbini.gov.np/notice/301",
      pdfUrl: "https://ppsc.lumbini.gov.np/media/notices/301.pdf",
      publishedPrinted: "मंसिर ४, २०८३",
      kind: "vacancy",
    });
  });

  it("never shows another level's notice, even if the API sent one", () => {
    const board = parseBoards(reply([row({ levels: ["level_7"] })]), "level_4", "lumbini");
    expect(board!.notices).toEqual([]);
  });

  it("drops a notice whose link is not an official address", () => {
    const board = parseBoards(
      reply([
        row({ url: "https://ppsc.lumbini.gov.np.evil.example/notice/1" }),
        row({ id: "b", url: "http://ppsc.lumbini.gov.np/notice/2" }),
      ]),
      "level_4",
      "lumbini",
    );
    expect(board!.notices).toEqual([]);
  });

  it("withholds a PDF link that is not official but keeps the notice", () => {
    const board = parseBoards(
      reply([row({ pdf_url: "https://files.example/x.pdf" })]),
      "level_4",
      "lumbini",
    );
    expect(board!.notices[0]!.pdfUrl).toBeNull();
  });

  it("returns no board for another province or a board that is not official", () => {
    expect(parseBoards(reply([row()]), "level_4", "koshi")).toBeNull();
    expect(
      parseBoards(
        reply([row()], { board_url: "https://evil.example/notices" }),
        "level_4",
        "lumbini",
      ),
    ).toBeNull();
  });

  it("treats anything malformed as no board", () => {
    expect(parseBoards(null, "level_4", "lumbini")).toBeNull();
    expect(parseBoards({ boards: "x" }, "level_4", "lumbini")).toBeNull();
    expect(parseBoards({ level: "level_4", boards: [{}] }, "level_4", "lumbini")).toBeNull();
  });

  it("an empty board is still a board, so the student is told it was read", () => {
    const board = parseBoards(reply([]), "level_4", "lumbini");
    expect(board).not.toBeNull();
    expect(board!.notices).toEqual([]);
  });

  it("says when a notice is for every technical post, not agriculture by name", () => {
    const board = parseBoards(
      reply([row(), row({ id: "t", scope: "technical" }), row({ id: "x", scope: "odd" })]),
      "level_4",
      "lumbini",
    );
    // No scope is an older API, which sent agriculture notices only; an
    // unknown one is dropped rather than guessed.
    expect(board!.notices.map((n) => n.scope)).toEqual(["agriculture", "technical"]);
  });

  it("keeps an AD date as given when the commission prints no BS date", () => {
    const board = parseBoards(
      reply([
        row({ published_bs_printed: "", published_ad: "2026-10-14" }),
        row({ id: "z", published_ad: "14 Oct" }),
      ]),
      "level_4",
      "lumbini",
    );
    expect(board!.notices.map((n) => n.publishedAd)).toEqual(["2026-10-14", null]);
  });

  it("maps an unknown kind to general instead of failing", () => {
    const board = parseBoards(reply([row({ kind: "something" })]), "level_4", "lumbini");
    expect(board!.notices[0]!.kind).toBe("general");
  });
});
