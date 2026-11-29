// The drafted question bank, one file per syllabus (lib/data/generated.ts
// checks every entry). A syllabus without a file has no drafted questions.

import level4 from "@/content/questions/lumbini-level-4-agriculture.json";
import level7 from "@/content/questions/lumbini-level-7-agriculture.json";
import type { Question } from "@/lib/contracts";
import { documents, syllabi } from "@/lib/data/demo";
import { parseBank } from "@/lib/data/generated";

const files: Record<string, unknown> = {
  "lumbini-level-4-agriculture": level4,
  "lumbini-level-7-agriculture": level7,
};

const known = new Set(Object.keys(documents));

export const generatedBySyllabus: Record<string, Question[]> = Object.fromEntries(
  syllabi.map((syllabus) => [
    syllabus.id,
    parseBank(files[syllabus.id], syllabus, known).questions,
  ]),
);
