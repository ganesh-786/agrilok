// The Ask conversation, kept in this tab only (sessionStorage).
//
// It holds what was asked and what came back, so a student can open a page
// from an answer, move between study pages or reload, and still find the
// conversation. It is gone when the tab is closed, it never leaves the
// device, and it can be cleared at any time (docs/privacy.md).
//
// A conversation belongs to one exam: the key is the exam's path, so a
// Level 4 conversation is never shown under Level 7.
//
// What is read back is trusted no more than anything else from outside. A
// stored entry of the wrong shape is dropped, and what survives is drawn by
// the same components as a fresh reply, which check every link again.

import { useSyncExternalStore } from "react";

import type { AskTurn } from "@/app/actions";

export type Turn = { id: string; turn: AskTurn };

const EVENT = "agrilok:ask-conversation";
/** Older turns fall off the top. A conversation is help with studying, not a record. */
export const MAX_TURNS = 20;
const EMPTY: Turn[] = [];

type Cached = { raw: string | null; turns: Turn[]; memoryOnly: boolean };
const cache = new Map<string, Cached>();

function keyFor(base: string): string {
  return `agrilok:ask-conversation:v1:${base}`;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Enough of the shape that drawing the turn cannot throw. */
export function isTurn(value: unknown): value is Turn {
  if (!isRecord(value) || typeof value.id !== "string" || !isRecord(value.turn)) return false;
  const { via, result } = value.turn;
  if (!isRecord(result) || typeof result.question !== "string") return false;
  if (via === "api") {
    return (
      ["answered", "refused", "unavailable"].includes(result.status as string) &&
      Array.isArray(result.citations) &&
      Array.isArray(result.consulted) &&
      isRecord(result.review) &&
      isRecord(result.cache) &&
      (result.web == null || (isRecord(result.web) && Array.isArray(result.web.pages)))
    );
  }
  if (via === "demo") {
    if (result.status === "answered") {
      return (
        isRecord(result.answer) &&
        Array.isArray(result.points) &&
        Array.isArray(result.citations) &&
        Array.isArray(result.relatedTopicIds)
      );
    }
    return result.status === "unsupported" || result.status === "unavailable";
  }
  return false;
}

export function parseTurns(raw: string | null): Turn[] {
  if (!raw) return EMPTY;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return EMPTY;
    const turns = parsed.filter(isTurn).slice(-MAX_TURNS);
    return turns.length ? turns : EMPTY;
  } catch {
    return EMPTY;
  }
}

function read(base: string): Turn[] {
  const cached = cache.get(base);
  // Storage is blocked or full: the conversation lives in memory for this page.
  if (cached?.memoryOnly) return cached.turns;
  let raw: string | null;
  try {
    raw = window.sessionStorage.getItem(keyFor(base));
  } catch {
    return cached?.turns ?? EMPTY;
  }
  if (cached && cached.raw === raw) return cached.turns;
  const turns = parseTurns(raw);
  cache.set(base, { raw, turns, memoryOnly: false });
  return turns;
}

function write(base: string, turns: Turn[]): void {
  const kept = turns.length ? turns.slice(-MAX_TURNS) : EMPTY;
  try {
    const key = keyFor(base);
    if (kept.length) {
      const raw = JSON.stringify(kept);
      window.sessionStorage.setItem(key, raw);
      cache.set(base, { raw, turns: kept, memoryOnly: false });
    } else {
      window.sessionStorage.removeItem(key);
      cache.set(base, { raw: null, turns: EMPTY, memoryOnly: false });
    }
  } catch {
    cache.set(base, { raw: null, turns: kept, memoryOnly: true });
  }
  window.dispatchEvent(new Event(EVENT));
}

/** Add a reply to the end. A reply already there (the same id) is not added twice. */
export function appendTurn(base: string, turn: Turn): void {
  const turns = read(base);
  if (turns.some((existing) => existing.id === turn.id)) return;
  write(base, [...turns, turn]);
}

export function clearConversation(base: string): void {
  write(base, EMPTY);
}

function subscribe(callback: () => void): () => void {
  window.addEventListener(EVENT, callback);
  return () => window.removeEventListener(EVENT, callback);
}

/** The conversation for one exam. Empty on the server and until the browser has been asked. */
export function useConversation(base: string): Turn[] {
  return useSyncExternalStore(
    subscribe,
    () => read(base),
    () => EMPTY,
  );
}
