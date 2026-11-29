// Notices read from a commission's own notice board (apps/api, /notices).
//
// The API already filters by level and host. This checks again on the way in,
// because a link a student taps has to pass the official-address check here
// (lib/official-links.ts), and a Level 7 notice must never reach a Level 4
// page whatever the API sends. Titles and printed dates are passed through
// exactly as the commission published them.

import type { LevelCode, ProvinceCode } from "@/lib/contracts";
import { checkOfficialLink } from "@/lib/official-links";

export type BoardKind = "vacancy" | "exam" | "result" | "syllabus" | "general";
const KINDS: readonly BoardKind[] = ["vacancy", "exam", "result", "syllabus", "general"];

export type BoardNotice = {
  id: string;
  title: string;
  url: string;
  pdfUrl: string | null;
  /** The date exactly as the commission printed it, in Bikram Sambat. */
  publishedPrinted: string;
  /** ISO date, only where the commission gives AD instead of a printed BS date. */
  publishedAd: string | null;
  kind: BoardKind;
  /** Shown because it names agriculture, or because it is for every technical post. */
  scope: "agriculture" | "technical";
};

export type OfficialBoard = {
  province: ProvinceCode;
  boardUrl: string;
  /** ISO day the board was read. */
  fetchedOn: string;
  notices: BoardNotice[];
};

type Raw = Record<string, unknown>;
const isObject = (value: unknown): value is Raw => typeof value === "object" && value !== null;
const text = (value: unknown): string | null =>
  typeof value === "string" && value.trim() ? value.trim() : null;

function official(address: unknown): string | null {
  const href = text(address);
  if (!href) return null;
  const link = checkOfficialLink(href);
  return link.ok && !link.archived ? link.href : null;
}

function notice(raw: unknown, level: LevelCode): BoardNotice | null {
  if (!isObject(raw)) return null;
  const levels = Array.isArray(raw.levels) ? raw.levels : [];
  if (!levels.includes(level)) return null;
  const id = text(raw.id);
  const title = text(raw.title);
  const url = official(raw.url);
  if (!id || !title || !url) return null;
  const scope = raw.scope === undefined ? "agriculture" : raw.scope;
  if (scope !== "agriculture" && scope !== "technical") return null;
  const kind = KINDS.includes(raw.kind as BoardKind) ? (raw.kind as BoardKind) : "general";
  return {
    id,
    title,
    url,
    pdfUrl: official(raw.pdf_url),
    publishedPrinted: text(raw.published_bs_printed) ?? "",
    publishedAd:
      typeof raw.published_ad === "string" && /^\d{4}-\d{2}-\d{2}$/.test(raw.published_ad)
        ? raw.published_ad
        : null,
    kind,
    scope,
  };
}

/** The board for this province from an API reply, or null when there is none. */
export function parseBoards(
  reply: unknown,
  level: LevelCode,
  province: ProvinceCode,
): OfficialBoard | null {
  if (!isObject(reply) || !Array.isArray(reply.boards)) return null;
  for (const raw of reply.boards) {
    if (!isObject(raw) || raw.province !== province) continue;
    const boardUrl = official(raw.board_url);
    const fetched = text(raw.fetched_at);
    if (!boardUrl || !fetched || !Array.isArray(raw.notices)) return null;
    return {
      province,
      boardUrl,
      fetchedOn: fetched.slice(0, 10),
      notices: raw.notices.flatMap((n) => notice(n, level) ?? []),
    };
  }
  return null;
}
