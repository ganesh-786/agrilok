import { describe, expect, it } from "vitest";

import { documents, syllabi } from "@/lib/data/demo";
import { parseBank } from "@/lib/data/generated";

const syllabus = syllabi.find((s) => s.id === "lumbini-level-4-agriculture")!;
const known = new Set(Object.keys(documents));
const t = (ne: string, en: string) => ({ ne, en });

const entry = (over: Record<string, unknown> = {}) => ({
  id: "gen-gk-1.6-abcdef0123",
  syllabusId: syllabus.id,
  subjectId: "gk",
  topicId: "gk-1.6",
  stem: t("कानूनको दृष्टिमा को समान हुन्छन्?", "Who are equal before the law?"),
  correct: t("सबै नागरिक", "All citizens"),
  wrong: [
    { text: t("मतदाता मात्र", "Voters only"), why: t("धारा १८", "Article 18") },
    { text: t("कर्मचारी मात्र", "Civil servants only"), why: t("धारा १८", "Article 18") },
    { text: t("पुरुष मात्र", "Men only"), why: t("धारा १८", "Article 18") },
  ],
  explanation: t("धारा १८ अनुसार।", "Under Article 18."),
  documentId: "REF-04",
  locator: t("धारा १८", "Article 18"),
  ...over,
});

describe("parseBank", () => {
  it("builds a drafted question, pending review, citing the document and article", () => {
    const { questions, dropped } = parseBank({ questions: [entry()] }, syllabus, known);
    expect(dropped).toEqual([]);
    const [q] = questions;
    expect(q?.review).toBe("ai_assisted_pending_review");
    expect(q?.origin).toBe("drafted");
    expect(q?.options).toHaveLength(4);
    expect(q?.options.find((o) => o.id === q.answer)?.text.en).toBe("All citizens");
    expect(q?.citation).toEqual({
      kind: "official",
      documentId: "REF-04",
      locator: t("धारा १८", "Article 18"),
      quote: null,
    });
  });

  it("never lets a file mark a question verified", () => {
    const { questions } = parseBank(
      { questions: [entry({ review: "verified" })] },
      syllabus,
      known,
    );
    expect(questions[0]?.review).toBe("ai_assisted_pending_review");
  });

  it.each([
    ["id", { id: "../../etc" }],
    ["another syllabus", { syllabusId: "lumbini-level-7-agriculture" }],
    ["unknown topic", { topicId: "nope" }],
    ["topic not under that subject", { subjectId: "u7" }],
    ["text missing in a language or too long", { stem: t("", "Who?") }],
    ["needs three wrong options with reasons", { wrong: [] }],
    ["cites an unknown document", { documentId: "NOT-A-DOC" }],
    ["no locator", { locator: null }],
  ])("leaves out an entry with %s", (reason, over) => {
    const { questions, dropped } = parseBank({ questions: [entry(over)] }, syllabus, known);
    expect(questions).toEqual([]);
    expect(dropped).toEqual([{ id: expect.any(String), reason }]);
  });

  it("keeps the first of two entries with one id", () => {
    const { questions, dropped } = parseBank({ questions: [entry(), entry()] }, syllabus, known);
    expect(questions).toHaveLength(1);
    expect(dropped[0]?.reason).toBe("duplicate id");
  });

  it("reads a missing or malformed file as no questions", () => {
    expect(parseBank(undefined, syllabus, known).questions).toEqual([]);
    expect(parseBank({ questions: "x" }, syllabus, known).questions).toEqual([]);
  });
});
