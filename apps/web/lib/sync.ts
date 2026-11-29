// Merging this device's progress with the copy kept for the student's account
// (ADR-0017). Pure functions, no storage and no network, so every rule here
// is tested (lib/sync.test.ts).
//
// The device is where progress is made, offline as often as not, so a merge
// never loses an answer either side recorded: each question keeps its more
// recent record, each studied topic its later time. The saved list is one
// choice, not a set, so the side that changed it last wins, and an unsave on
// one phone stays unsaved.

import type { AnswerRecord, MockRecord, SyllabusProgress } from "@/lib/practice";
import { DAYS_KEPT, MOCK_HISTORY_LIMIT, sortMocks } from "@/lib/practice";

/** What the account keeps: the device's record without its mock tests, which travel apart. */
export type RemoteProgress = Omit<SyllabusProgress, "mocks">;

function time(value: string | null | undefined): number {
  const parsed = value ? Date.parse(value) : Number.NaN;
  return Number.isNaN(parsed) ? Number.NEGATIVE_INFINITY : parsed;
}

function newer<T>(
  local: Record<string, T>,
  remote: Record<string, T>,
  when: (value: T) => number,
): Record<string, T> {
  const merged: Record<string, T> = { ...remote };
  for (const [key, value] of Object.entries(local)) {
    const other = merged[key];
    // A tie keeps this device's record: it is the one the student just saw.
    if (other === undefined || when(value) >= when(other)) merged[key] = value;
  }
  return merged;
}

function latestStudy(progress: Pick<SyllabusProgress, "studied">): number {
  return Math.max(Number.NEGATIVE_INFINITY, ...Object.values(progress.studied).map(time));
}

export function mergeProgress(
  local: SyllabusProgress,
  remote: RemoteProgress | null,
): SyllabusProgress {
  if (!remote) return local;
  const answers = newer<AnswerRecord>(local.answers, remote.answers, (r) => time(r.lastAt));
  const studied = newer<string>(local.studied, remote.studied, time);

  const localSaved = time(local.savedAt);
  const remoteSaved = time(remote.savedAt);
  let saved: string[];
  let savedAt: string | null;
  if (localSaved === Number.NEGATIVE_INFINITY && remoteSaved === Number.NEGATIVE_INFINITY) {
    // Neither side says when: from before savedAt existed. Keep both.
    saved = [...new Set([...local.saved, ...remote.saved])];
    savedAt = null;
  } else if (localSaved >= remoteSaved) {
    saved = local.saved;
    savedAt = local.savedAt ?? null;
  } else {
    saved = remote.saved;
    savedAt = remote.savedAt ?? null;
  }

  const lastTopicId =
    latestStudy(local) >= latestStudy(remote)
      ? (local.lastTopicId ?? remote.lastTopicId)
      : (remote.lastTopicId ?? local.lastTopicId);

  return {
    answers,
    studied,
    lastTopicId: lastTopicId ?? null,
    saved,
    savedAt,
    // Days practised on either device; a streak counts both.
    ...(local.days || remote.days
      ? {
          days: [...new Set([...(local.days ?? []), ...(remote.days ?? [])])]
            .sort()
            .slice(-DAYS_KEPT),
        }
      : {}),
    ...(local.mocks ? { mocks: local.mocks } : {}),
  };
}

export function toRemote(progress: SyllabusProgress): RemoteProgress {
  return {
    answers: progress.answers,
    studied: progress.studied,
    lastTopicId: progress.lastTopicId,
    saved: progress.saved,
    savedAt: progress.savedAt ?? null,
    ...(progress.days ? { days: progress.days } : {}),
  };
}

/** Every mock test either side has, once, newest first; those the account has are synced. */
export function mergeMocks(
  local: readonly MockRecord[],
  remote: readonly MockRecord[],
): MockRecord[] {
  const byId = new Map<string, MockRecord>();
  for (const record of remote) byId.set(record.id, { ...record, synced: true });
  for (const record of local) {
    const kept = byId.get(record.id);
    byId.set(record.id, kept ? { ...record, synced: true } : record);
  }
  return sortMocks([...byId.values()]).slice(0, MOCK_HISTORY_LIMIT);
}

// --- The API's wire format for a mock test (snake_case, as every API body) ----------------

export type ApiMockAttempt = {
  id: string;
  syllabus_id: string;
  started_at: string;
  submitted_at: string;
  minutes_allowed: number;
  seconds_used: number;
  question_count: number;
  real_question_count: number;
  correct: number;
  wrong: number;
  skipped: number;
  net: number;
  out_of: number;
  timed_out: boolean;
  by_subject: { subject_id: string; right: number; total: number }[];
};

export function toApiMock(record: MockRecord, syllabusId: string): ApiMockAttempt {
  return {
    id: record.id,
    syllabus_id: syllabusId,
    started_at: record.startedAt,
    submitted_at: record.submittedAt,
    minutes_allowed: record.minutesAllowed,
    seconds_used: record.secondsUsed,
    question_count: record.questionCount,
    real_question_count: record.realQuestionCount,
    correct: record.correct,
    wrong: record.wrong,
    skipped: record.skipped,
    net: record.net,
    out_of: record.outOf,
    timed_out: record.timedOut,
    by_subject: record.bySubject.map((s) => ({
      subject_id: s.subjectId,
      right: s.right,
      total: s.total,
    })),
  };
}

export function fromApiMock(attempt: ApiMockAttempt): MockRecord {
  return {
    id: attempt.id,
    startedAt: attempt.started_at,
    submittedAt: attempt.submitted_at,
    minutesAllowed: attempt.minutes_allowed,
    secondsUsed: attempt.seconds_used,
    questionCount: attempt.question_count,
    realQuestionCount: attempt.real_question_count,
    correct: attempt.correct,
    wrong: attempt.wrong,
    skipped: attempt.skipped,
    net: attempt.net,
    outOf: attempt.out_of,
    timedOut: attempt.timed_out,
    bySubject: attempt.by_subject.map((s) => ({
      subjectId: s.subject_id,
      right: s.right,
      total: s.total,
    })),
    synced: true,
  };
}
