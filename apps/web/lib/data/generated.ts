// Practice questions drafted from admitted source text by the ingestion
// pipeline (services/ingestion/src/ingestion/questions.py, ADR-0018).
//
// The files are data a script wrote, so every entry is checked before it can
// reach a student: it must belong to this syllabus, sit under a real topic of
// the right subject, have three wrong options with reasons in both languages,
// and cite a document the app knows. An entry that fails is left out, never
// repaired. Every question is built by `question()`, which marks it
// AI-assisted and pending review whatever the file says: a person changes
// that, never a script.

import type { Question, Syllabus, Text } from "@/lib/contracts";
import { official, question } from "@/lib/data/demo/build";

const ID = /^gen-[A-Za-z0-9._-]{1,80}$/;

type Entry = {
  id: string;
  syllabusId: string;
  subjectId: string;
  topicId: string;
  stem: Text;
  correct: Text;
  wrong: { text: Text; why: Text }[];
  explanation: Text;
  documentId: string;
  locator: Text;
};

function isText(value: unknown, max: number): value is Text {
  if (!value || typeof value !== "object") return false;
  const { ne, en } = value as Record<string, unknown>;
  return (
    typeof ne === "string" &&
    typeof en === "string" &&
    ne.trim().length > 0 &&
    en.trim().length > 0 &&
    ne.length <= max &&
    en.length <= max
  );
}

export type BankResult = { questions: Question[]; dropped: { id: string; reason: string }[] };

export function parseBank(
  data: unknown,
  syllabus: Syllabus,
  knownDocuments: Set<string>,
): BankResult {
  const entries =
    data && typeof data === "object" && Array.isArray((data as { questions?: unknown }).questions)
      ? ((data as { questions: unknown[] }).questions as unknown[])
      : [];
  const subjectOf = new Map(
    syllabus.subjects.flatMap((subject) => subject.topics.map((topic) => [topic.id, subject.id])),
  );
  const questions: Question[] = [];
  const dropped: BankResult["dropped"] = [];
  const seen = new Set<string>();

  for (const raw of entries) {
    const e = raw as Partial<Entry>;
    const id = typeof e?.id === "string" ? e.id : "(no id)";
    const reason = !ID.test(id)
      ? "id"
      : seen.has(id)
        ? "duplicate id"
        : e.syllabusId !== syllabus.id
          ? "another syllabus"
          : typeof e.topicId !== "string" || !subjectOf.has(e.topicId)
            ? "unknown topic"
            : subjectOf.get(e.topicId) !== e.subjectId
              ? "topic not under that subject"
              : !isText(e.stem, 400) || !isText(e.correct, 220) || !isText(e.explanation, 900)
                ? "text missing in a language or too long"
                : !Array.isArray(e.wrong) ||
                    e.wrong.length !== 3 ||
                    !e.wrong.every((w) => isText(w?.text, 220) && isText(w?.why, 400))
                  ? "needs three wrong options with reasons"
                  : typeof e.documentId !== "string" || !knownDocuments.has(e.documentId)
                    ? "cites an unknown document"
                    : !isText(e.locator, 120)
                      ? "no locator"
                      : null;
    if (reason) {
      dropped.push({ id, reason });
      continue;
    }
    const entry = e as Entry;
    seen.add(id);
    questions.push(
      question({
        id: entry.id,
        syllabusId: entry.syllabusId,
        subjectId: entry.subjectId,
        topicId: entry.topicId,
        origin: "drafted",
        provenance: "official",
        stem: entry.stem,
        correct: entry.correct,
        wrong: entry.wrong.map((w) => [w.text, w.why] as [Text, Text]),
        explanation: entry.explanation,
        // No quote: a stored passage can carry a legacy font's damage, and
        // showing it as the document's words would misquote it. The document
        // and the article are named and linked instead.
        citation: official(entry.documentId, entry.locator),
      }),
    );
  }
  return { questions, dropped };
}
