import { describe, expect, it } from "vitest";

import {
  answeredToday,
  EMPTY_PROGRESS,
  masteryCounts,
  nextFocus,
  streak,
  topicMastery,
  weakestSubject,
  withDay,
  type AnswerRecord,
  type SyllabusProgress,
} from "@/lib/practice";
import { mergeProgress } from "@/lib/sync";

const record = (lastCorrect: boolean, lastAt = "2026-11-28T06:00:00.000Z"): AnswerRecord => ({
  attempts: 1,
  correct: lastCorrect ? 1 : 0,
  lastChoice: "a",
  lastCorrect,
  lastAt,
  stage: lastCorrect ? 0 : 1,
  due: null,
});

const progress = (answers: Record<string, AnswerRecord>, over: Partial<SyllabusProgress> = {}) => ({
  ...EMPTY_PROGRESS,
  answers,
  ...over,
});

describe("streak", () => {
  it("counts days in a row ending today", () => {
    expect(streak(["2026-11-26", "2026-11-27", "2026-11-28"], "2026-11-28")).toBe(3);
  });

  it("keeps yesterday's streak alive before today's first answer", () => {
    expect(streak(["2026-11-26", "2026-11-27"], "2026-11-28")).toBe(2);
  });

  it("starts again after a missed day", () => {
    expect(streak(["2026-11-24", "2026-11-25", "2026-11-28"], "2026-11-28")).toBe(1);
    expect(streak(["2026-11-24", "2026-11-25"], "2026-11-28")).toBe(0);
    expect(streak(undefined, "2026-11-28")).toBe(0);
  });

  it("records each day once, oldest first, and keeps a bounded number", () => {
    expect(withDay(["2026-11-28", "2026-11-27"], "2026-11-28")).toEqual([
      "2026-11-27",
      "2026-11-28",
    ]);
    const long = Array.from(
      { length: 130 },
      (_, i) => `2026-0${1 + Math.floor(i / 28)}-${String(1 + (i % 28)).padStart(2, "0")}`,
    );
    expect(withDay(long, "2026-11-28")).toHaveLength(120);
  });

  it("joins the days practised on two devices", () => {
    const merged = mergeProgress(
      progress({}, { days: ["2026-11-27"] }),
      progress({}, { days: ["2026-11-26", "2026-11-27"] }),
    );
    expect(merged.days).toEqual(["2026-11-26", "2026-11-27"]);
  });
});

describe("answeredToday", () => {
  it("counts questions last answered on today's Nepal date", () => {
    const p = progress({
      // 23:30 in Kathmandu on the 28th is 17:45 UTC.
      q1: record(true, "2026-11-28T17:45:00.000Z"),
      // 00:10 in Kathmandu on the 29th is still the 28th in UTC.
      q2: record(false, "2026-11-28T18:25:00.000Z"),
      q3: record(true, "2026-11-27T06:00:00.000Z"),
    });
    expect(answeredToday(p, "2026-11-28")).toBe(1);
    expect(answeredToday(p, "2026-11-29")).toBe(1);
  });
});

describe("topicMastery", () => {
  const map = { a1: "A", a2: "A", a3: "A", a4: "A", a5: "A", a6: "A", b1: "B", b2: "B", c1: "C" };

  it("calls a topic strong only after enough right answers", () => {
    const states = topicMastery(
      progress({
        a1: record(true),
        a2: record(true),
        a3: record(true),
        a4: record(true),
        a5: record(false),
        b1: record(true),
      }),
      map,
    );
    expect(states.get("A")).toBe("strong");
    expect(states.get("B")).toBe("practising");
    expect(states.get("C")).toBe("not_started");
  });

  it("never makes a topic strong from one lucky answer", () => {
    expect(topicMastery(progress({ a1: record(true) }), map).get("A")).toBe("practising");
  });

  it("lets a small topic be strong once all its questions are right", () => {
    expect(topicMastery(progress({ b1: record(true), b2: record(true) }), map).get("B")).toBe(
      "strong",
    );
  });

  it("drops back from strong when recent answers go wrong", () => {
    const answers = Object.fromEntries(
      ["a1", "a2", "a3", "a4", "a5"].map((id, i) => [id, record(i < 3)]),
    );
    expect(topicMastery(progress(answers), map).get("A")).toBe("practising");
  });

  it("counts topics by state", () => {
    const counts = masteryCounts(
      topicMastery(progress({ b1: record(true), b2: record(true) }), map),
    );
    expect(counts).toEqual({ not_started: 2, practising: 0, strong: 1 });
  });
});

describe("nextFocus", () => {
  const map = { a1: "A", a2: "A", a3: "A", b1: "B", b2: "B", b3: "B" };
  const weakBoth = progress({
    a1: record(false),
    a2: record(false),
    a3: record(true),
    b1: record(false),
    b2: record(false),
    b3: record(false),
  });

  it("suggests the weakest judged topic", () => {
    expect(nextFocus(weakBoth, map)?.topicId).toBe("B");
  });

  it("prefers a weak topic the student just practised", () => {
    expect(nextFocus(weakBoth, map, ["A"])?.topicId).toBe("A");
  });

  it("says nothing before three answers in a topic", () => {
    expect(nextFocus(progress({ a1: record(false), a2: record(false) }), map)).toBeNull();
  });
});

describe("weakestSubject", () => {
  it("names the subject with the smallest share right, the larger one on a tie", () => {
    expect(
      weakestSubject([
        { subjectId: "s1", right: 3, total: 4 },
        { subjectId: "s2", right: 1, total: 4 },
        { subjectId: "s3", right: 0, total: 1 },
        { subjectId: "s4", right: 0, total: 3 },
      ])?.subjectId,
    ).toBe("s4");
  });

  it("is null when every subject was answered right", () => {
    expect(weakestSubject([{ subjectId: "s1", right: 2, total: 2 }])).toBeNull();
  });
});
