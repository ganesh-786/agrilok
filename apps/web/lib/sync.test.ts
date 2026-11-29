import { describe, expect, it } from "vitest";

import {
  addMock,
  EMPTY_PROGRESS,
  MOCK_HISTORY_LIMIT,
  mockRecord,
  mockTrend,
  type AnswerRecord,
  type MockRecord,
  type SyllabusProgress,
} from "@/lib/practice";
import { fromApiMock, mergeMocks, mergeProgress, toApiMock, toRemote } from "@/lib/sync";

const answer = (lastAt: string, lastChoice: AnswerRecord["lastChoice"] = "a"): AnswerRecord => ({
  attempts: 1,
  correct: 0,
  lastChoice,
  lastCorrect: false,
  lastAt,
  stage: 1,
  due: "2026-11-29",
});

const progress = (over: Partial<SyllabusProgress> = {}): SyllabusProgress => ({
  ...EMPTY_PROGRESS,
  ...over,
});

const mock = (id: string, submittedAt: string, over: Partial<MockRecord> = {}): MockRecord => ({
  id,
  startedAt: "2026-11-01T00:00:00.000Z",
  submittedAt,
  minutesAllowed: 15,
  secondsUsed: 600,
  questionCount: 10,
  realQuestionCount: 50,
  correct: 5,
  wrong: 3,
  skipped: 2,
  net: 4.4,
  outOf: 10,
  timedOut: false,
  bySubject: [],
  ...over,
});

describe("mergeProgress", () => {
  it("keeps every answer either side recorded, the newer record for each question", () => {
    const local = progress({
      answers: { q1: answer("2026-11-28T08:00:00.000Z", "b"), q2: answer("2026-11-20T00:00:00Z") },
    });
    const remote = progress({
      answers: { q1: answer("2026-11-27T08:00:00Z", "c"), q3: answer("2026-11-21T00:00:00Z") },
    });
    const merged = mergeProgress(local, remote);
    expect(Object.keys(merged.answers).sort()).toEqual(["q1", "q2", "q3"]);
    expect(merged.answers.q1?.lastChoice).toBe("b");
  });

  it("takes the other device's answer when it is the newer one, whatever the time format", () => {
    const local = progress({ answers: { q1: answer("2026-11-27T08:00:00.000Z", "b") } });
    // The API writes times without milliseconds; the comparison is by time, not text.
    const remote = progress({ answers: { q1: answer("2026-11-28T08:00:00Z", "d") } });
    expect(mergeProgress(local, remote).answers.q1?.lastChoice).toBe("d");
  });

  it("keeps this device's record on a tie", () => {
    const at = "2026-11-28T08:00:00.000Z";
    const merged = mergeProgress(
      progress({ answers: { q1: answer(at, "a") } }),
      progress({ answers: { q1: answer("2026-11-28T08:00:00Z", "c") } }),
    );
    expect(merged.answers.q1?.lastChoice).toBe("a");
  });

  it("lets the device that changed the saved list last decide it, so an unsave sticks", () => {
    const unsavedHere = progress({ saved: [], savedAt: "2026-11-28T09:00:00.000Z" });
    const olderThere = progress({ saved: ["q1", "q2"], savedAt: "2026-11-27T09:00:00Z" });
    expect(mergeProgress(unsavedHere, olderThere).saved).toEqual([]);
    expect(mergeProgress(olderThere, unsavedHere).saved).toEqual([]);
  });

  it("keeps both saved lists when neither says when it changed", () => {
    const merged = mergeProgress(progress({ saved: ["q1"] }), progress({ saved: ["q2", "q1"] }));
    expect(merged.saved.sort()).toEqual(["q1", "q2"]);
  });

  it("resumes at the topic studied most recently on either device", () => {
    const local = progress({ studied: { t1: "2026-11-20T00:00:00Z" }, lastTopicId: "t1" });
    const remote = progress({ studied: { t2: "2026-11-25T00:00:00Z" }, lastTopicId: "t2" });
    const merged = mergeProgress(local, remote);
    expect(merged.lastTopicId).toBe("t2");
    expect(Object.keys(merged.studied).sort()).toEqual(["t1", "t2"]);
  });

  it("never sends the mock tests inside the progress record, and keeps them through a merge", () => {
    const local = progress({ mocks: [mock("m1", "2026-11-28T00:00:00Z")] });
    expect(toRemote(local)).not.toHaveProperty("mocks");
    expect(mergeProgress(local, toRemote(progress()))?.mocks?.map((m) => m.id)).toEqual(["m1"]);
  });

  it("with nothing kept yet, the device's progress is the progress", () => {
    const local = progress({ answers: { q1: answer("2026-11-28T00:00:00Z") } });
    expect(mergeProgress(local, null)).toBe(local);
  });
});

describe("mergeMocks", () => {
  it("lists every attempt once, newest first, and marks those the account has", () => {
    const merged = mergeMocks(
      [mock("a", "2026-11-28T00:00:00Z"), mock("b", "2026-11-26T00:00:00Z")],
      [mock("b", "2026-11-26T00:00:00Z"), mock("c", "2026-11-27T00:00:00Z")],
    );
    expect(merged.map((m) => [m.id, !!m.synced])).toEqual([
      ["a", false],
      ["c", true],
      ["b", true],
    ]);
  });

  it("keeps the newest fifty", () => {
    const many = Array.from({ length: 60 }, (_, i) =>
      mock(`m${i}`, new Date(Date.UTC(2026, 0, 1 + i)).toISOString()),
    );
    const merged = mergeMocks(many, []);
    expect(merged).toHaveLength(MOCK_HISTORY_LIMIT);
    expect(merged[0]?.id).toBe("m59");
  });
});

describe("the API's mock format", () => {
  it("round-trips a record without losing a field", () => {
    const record = mock("6f9c1d6e-0000-4000-8000-000000000001", "2026-11-28T00:12:00.000Z", {
      bySubject: [{ subjectId: "s1", right: 3, total: 4 }],
      timedOut: true,
    });
    expect(fromApiMock(toApiMock(record, "lumbini-level-4-agriculture"))).toEqual({
      ...record,
      synced: true,
    });
  });
});

describe("mockRecord", () => {
  const base = {
    id: "x",
    startedAt: Date.UTC(2026, 10, 28, 6, 0, 0),
    minutesAllowed: 15,
    realQuestionCount: 50,
    marksPerQuestion: 2,
    negativePercent: 20,
    timedOut: false,
  };

  it("scores with the paper's marks and deductions, per subject", () => {
    const record = mockRecord({
      ...base,
      submittedAt: base.startedAt + 9 * 60_000,
      results: [
        { subjectId: "s1", outcome: "correct" },
        { subjectId: "s1", outcome: "wrong" },
        { subjectId: "s2", outcome: "skipped" },
      ],
    });
    expect(record).toMatchObject({
      questionCount: 3,
      correct: 1,
      wrong: 1,
      skipped: 1,
      net: 1.6,
      outOf: 6,
      secondsUsed: 540,
    });
    expect(record.bySubject).toEqual([
      { subjectId: "s1", right: 1, total: 2 },
      { subjectId: "s2", right: 0, total: 1 },
    ]);
  });

  it("counts a clock that ran on while the phone slept as the time allowed", () => {
    const record = mockRecord({
      ...base,
      submittedAt: base.startedAt + 5 * 3_600_000,
      timedOut: true,
      results: [{ subjectId: "s1", outcome: "skipped" }],
    });
    expect(record.secondsUsed).toBe(15 * 60);
  });

  it("never records a real paper smaller than the mock taken from it", () => {
    const record = mockRecord({
      ...base,
      realQuestionCount: 0,
      submittedAt: base.startedAt,
      results: [{ subjectId: "s1", outcome: "correct" }],
    });
    expect(record.realQuestionCount).toBe(1);
  });
});

describe("mock history", () => {
  it("adds a mock once, newest first", () => {
    let p = addMock(progress(), mock("a", "2026-11-26T00:00:00Z"));
    p = addMock(p, mock("b", "2026-11-28T00:00:00Z"));
    p = addMock(p, mock("a", "2026-11-26T00:00:00Z"));
    expect(p.mocks?.map((m) => m.id)).toEqual(["b", "a"]);
  });

  it("compares the latest attempt with the one before, and finds the best share", () => {
    const trend = mockTrend([
      mock("old", "2026-11-20T00:00:00Z", { net: 8, outOf: 10 }),
      mock("new", "2026-11-28T00:00:00Z", { net: 30, outOf: 100 }),
      mock("mid", "2026-11-24T00:00:00Z", { net: 5, outOf: 10 }),
    ]);
    expect(trend?.latest.id).toBe("new");
    expect(trend?.previous?.id).toBe("mid");
    expect(trend?.bestShare).toBe(0.8);
    expect(trend?.attempts).toBe(3);
  });

  it("has no trend before the first mock test", () => {
    expect(mockTrend([])).toBeNull();
  });
});
