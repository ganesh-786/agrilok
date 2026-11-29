// Keeping this device's progress with the student's anonymous account
// (ADR-0017), for students who turned it on.
//
// The device stays the record: every screen reads lib/client/progress.ts,
// works offline, and never waits for this. Here, once a page opens, the
// account's copy is fetched and merged in (lib/sync.ts), and from then on a
// change is sent a few seconds after it happens. Any failure (offline, the API
// asleep on a free host, a refused token) simply leaves the device copy as it
// is and tries again on the next change or page.

import { useSyncExternalStore } from "react";

import { onProgressChange, readProgress, replaceProgress } from "@/lib/client/progress";
import type { MockRecord } from "@/lib/practice";
import {
  fromApiMock,
  mergeMocks,
  mergeProgress,
  toApiMock,
  toRemote,
  type ApiMockAttempt,
  type RemoteProgress,
} from "@/lib/sync";

export type AccountState = { available: boolean; signedIn: boolean };

const PUSH_DELAY_MS = 4_000;
const EVENT = "agrilok:account";

let account: AccountState | null = null;
let loading: Promise<void> | null = null;
// True only while this module writes the device record itself (a merge,
// marking mocks synced). Those writes are not the student's and must not
// schedule another upload. Writes are synchronous, so this never spans a
// network wait, and an answer given during an upload is still sent.
let writingOurselves = false;
// Set while the kept copy is being deleted: nothing new is sent meanwhile.
let stopping = false;
// The exchange with the account in progress, if any.
let current: Promise<void> | null = null;
const STOP_WAIT_MS = 3_000;

function quietly(change: () => void): void {
  writingOurselves = true;
  try {
    change();
  } finally {
    writingOurselves = false;
  }
}

function announce(next: AccountState): void {
  account = next;
  window.dispatchEvent(new Event(EVENT));
}

async function loadAccount(): Promise<void> {
  try {
    const response = await fetch("/api/me", { cache: "no-store" });
    announce(
      response.ok
        ? ((await response.json()) as AccountState)
        : { available: false, signedIn: false },
    );
  } catch {
    // Offline: accounts may exist, this page just cannot tell yet.
    announce({ available: false, signedIn: false });
  }
}

function subscribe(callback: () => void): () => void {
  window.addEventListener(EVENT, callback);
  if (!account && !loading) loading = loadAccount().finally(() => (loading = null));
  return () => window.removeEventListener(EVENT, callback);
}

/** Whether accounts exist here and this browser keeps one. Null until known. */
export function useAccount(): AccountState | null {
  return useSyncExternalStore(
    subscribe,
    () => account,
    () => null,
  );
}

export class KeepError extends Error {
  constructor(readonly status: number) {
    super(`account request failed: ${status}`);
  }
}

/** Turn on keeping: make the anonymous account. The page's sync then copies progress up. */
export async function startKeeping(): Promise<void> {
  const response = await fetch("/api/me", { method: "POST" });
  if (!response.ok) throw new KeepError(response.status);
  announce((await response.json()) as AccountState);
}

/** Delete the account's copy and sign this browser out. The device's own progress stays. */
export async function stopKeeping(): Promise<void> {
  stopping = true;
  try {
    // Let a save already on its way finish, so the delete covers it. Not for
    // long: the database refuses a save that arrives after the delete anyway.
    if (current) {
      await Promise.race([
        current,
        new Promise<void>((resolve) => window.setTimeout(resolve, STOP_WAIT_MS)),
      ]);
    }
    const response = await fetch("/api/me", { method: "DELETE" });
    if (!response.ok) throw new KeepError(response.status);
    announce({ available: true, signedIn: false });
  } finally {
    stopping = false;
  }
}

function paths(levelSlug: string, syllabusId: string) {
  const base = `/api/me/${levelSlug}/${encodeURIComponent(syllabusId)}`;
  return { progress: `${base}/progress`, mocks: `${base}/mocks` };
}

async function pull(levelSlug: string, syllabusId: string): Promise<boolean> {
  const { progress, mocks } = paths(levelSlug, syllabusId);
  const [p, m] = await Promise.all([
    fetch(progress, { cache: "no-store" }),
    fetch(mocks, { cache: "no-store" }),
  ]);
  if (p.status === 401 || m.status === 401) {
    announce({ available: true, signedIn: false });
    return false;
  }
  if (!p.ok || !m.ok) return false;
  const remote = ((await p.json()) as { data: RemoteProgress | null }).data;
  const remoteMocks = ((await m.json()) as ApiMockAttempt[]).map(fromApiMock);
  quietly(() =>
    replaceProgress(syllabusId, (current) => {
      const merged = mergeProgress(current, remote);
      return { ...merged, mocks: mergeMocks(current.mocks ?? [], remoteMocks) };
    }),
  );
  return true;
}

async function push(levelSlug: string, syllabusId: string): Promise<void> {
  const { progress, mocks } = paths(levelSlug, syllabusId);
  const local = readProgress(syllabusId);
  const saved = await fetch(progress, {
    method: "PUT",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(toRemote(local)),
  });
  if (saved.status === 401) {
    announce({ available: true, signedIn: false });
    return;
  }
  const unsynced = (local.mocks ?? []).filter((record) => !record.synced);
  const done: string[] = [];
  for (const record of unsynced) {
    if (stopping) break;
    const sent = await fetch(mocks, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(toApiMock(record, syllabusId)),
    });
    if (sent.ok) done.push(record.id);
  }
  if (done.length) {
    quietly(() =>
      replaceProgress(syllabusId, (latest) => ({
        ...latest,
        mocks: (latest.mocks ?? []).map((record: MockRecord) =>
          done.includes(record.id) ? { ...record, synced: true } : record,
        ),
      })),
    );
  }
}

/**
 * Keep one syllabus in step while its page is open. Returns the stop function.
 * Only one syllabus at a time: the page belongs to one exam, and a merge never
 * reaches across levels.
 */
export function syncSyllabus(levelSlug: string, syllabusId: string): () => void {
  let stopped = false;
  let timer: number | null = null;
  let busy = false;
  let again = false;

  const run = (first: boolean): Promise<void> => {
    const underWay = busy;
    const exchange = exchangeOnce(first);
    if (busy && !underWay) {
      current = exchange;
      void exchange.finally(() => {
        if (current === exchange) current = null;
      });
    }
    return exchange;
  };

  const exchangeOnce = async (first: boolean) => {
    if (stopped || stopping || !account?.signedIn) return;
    if (busy) {
      again = true;
      return;
    }
    busy = true;
    try {
      if (first && !(await pull(levelSlug, syllabusId))) return;
      if (stopping) return;
      await push(levelSlug, syllabusId);
    } catch {
      // Offline or the API asleep; the next change tries again.
    } finally {
      busy = false;
      if (again && !stopped) {
        again = false;
        schedule();
      }
    }
  };

  const schedule = () => {
    if (timer !== null) window.clearTimeout(timer);
    timer = window.setTimeout(() => void run(false), PUSH_DELAY_MS);
  };

  const unsubscribe = onProgressChange(() => {
    if (!writingOurselves) schedule();
  });
  const onAccount = () => {
    if (account?.signedIn) void run(true);
  };
  window.addEventListener(EVENT, onAccount);
  if (account?.signedIn) void run(true);
  else if (!account && !loading) loading = loadAccount().finally(() => (loading = null));

  return () => {
    stopped = true;
    if (timer !== null) window.clearTimeout(timer);
    unsubscribe();
    window.removeEventListener(EVENT, onAccount);
  };
}
