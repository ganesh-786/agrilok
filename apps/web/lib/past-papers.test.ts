import { describe, expect, it } from "vitest";

import data from "@/content/past-papers.json";

import { pastPapersFor, toPaper } from "./past-papers";

// Invented, shaped like the export.
const paper = toPaper({
  id: "example",
  title: "Example paper",
  level: "level_4",
  province: "koshi",
  checked_against: "https://psc.koshi.gov.np/example/",
  questions: [
    {
      id: "E-1",
      number: 1,
      question: "Q?",
      answer: "A. An answer",
      group: "agri_extension",
      checked_on: "2026-09-18",
    },
  ],
});

describe("pastPapersFor", () => {
  it("offers a Level 4 paper to Level 4 only", () => {
    expect(pastPapersFor("level_4", [paper])).toEqual([paper]);
    expect(pastPapersFor("level_7", [paper])).toEqual([]);
  });

  it("never carries options", () => {
    expect(Object.keys(paper.questions[0]!).sort()).toEqual(
      ["answer", "checkedOn", "group", "id", "number", "question"].sort(),
    );
  });

  it("ships no paper until one is listed as published", () => {
    expect(data.papers).toEqual([]);
    expect(pastPapersFor("level_4")).toEqual([]);
    expect(pastPapersFor("level_7")).toEqual([]);
  });
});
