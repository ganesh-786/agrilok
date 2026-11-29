// Real past-paper questions, exported from the golden set
// (services/evaluation, evaluation.past_papers). Only the stem and the answer
// the paper keyed as correct were recorded, never the other options, so they
// are practised as question and answer cards. Nothing here is written by us.

import data from "@/content/past-papers.json";
import type { GroupCode, LevelCode, ProvinceCode } from "@/lib/contracts";

export type PastQuestion = {
  id: string;
  number: number;
  question: string;
  answer: string;
  group: GroupCode | null;
  /** ISO day a person checked the keyed answer. */
  checkedOn: string;
};

export type PastPaper = {
  id: string;
  title: string;
  level: LevelCode;
  province: ProvinceCode | null;
  /** The commission page the answer key was checked against, when recorded. */
  checkedAgainst: string | null;
  questions: PastQuestion[];
};

// Spelled out: the export holds no paper until one is listed as published, and
// the type of an empty list says nothing.
type RawPaper = {
  id: string;
  title: string;
  level: string;
  province: string | null;
  checked_against: string | null;
  questions: {
    id: string;
    number: number;
    question: string;
    answer: string;
    group: string | null;
    checked_on: string;
  }[];
};

export function toPaper(raw: RawPaper): PastPaper {
  return {
    id: raw.id,
    title: raw.title,
    level: raw.level as LevelCode,
    province: (raw.province ?? null) as ProvinceCode | null,
    checkedAgainst: raw.checked_against ?? null,
    questions: raw.questions.map((q) => ({
      id: q.id,
      number: q.number,
      question: q.question,
      answer: q.answer,
      group: (q.group ?? null) as GroupCode | null,
      checkedOn: q.checked_on,
    })),
  };
}

const PAPERS: PastPaper[] = (data.papers as RawPaper[]).map(toPaper);

/** Papers for one level only: a Level 4 paper is never offered to Level 7. */
export function pastPapersFor(level: LevelCode, papers: PastPaper[] = PAPERS): PastPaper[] {
  return papers.filter((paper) => paper.level === level && paper.questions.length > 0);
}
