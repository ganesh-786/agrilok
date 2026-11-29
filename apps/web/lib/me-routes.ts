import "server-only";

import { NextResponse, type NextRequest } from "next/server";

import { AccountError } from "@/lib/account";
import { levelFromSlug } from "@/lib/levels";
import type { LevelCode } from "@/lib/types";

// Shared checks for the /api/me routes, the only routes that act for a
// student's account.

const ID = /^[A-Za-z0-9._-]{1,64}$/;
/** The API refuses more; this stops a body that size before it is read. */
export const MAX_BODY_BYTES = 300_000;

/**
 * A request that changes something must come from an agrilok page. The
 * session cookies are SameSite=Lax, which already keeps them off a POST from
 * another site; this is the second lock, and it costs nothing.
 */
export function crossSite(request: NextRequest): NextResponse | null {
  const origin = request.headers.get("origin");
  const host = request.headers.get("x-forwarded-host") ?? request.headers.get("host");
  let fromHost: string | null = null;
  try {
    fromHost = origin ? new URL(origin).host : null;
  } catch {
    fromHost = null;
  }
  if (!fromHost || !host || fromHost !== host) {
    return NextResponse.json({ error: "not from agrilok" }, { status: 403 });
  }
  return null;
}

export function scope(
  levelSlug: string,
  syllabusId: string,
): { level: LevelCode; syllabusId: string } | null {
  const level = levelFromSlug(levelSlug);
  return level && ID.test(syllabusId) ? { level, syllabusId } : null;
}

export async function readBody(request: NextRequest): Promise<unknown | NextResponse> {
  const declared = Number(request.headers.get("content-length") ?? "0");
  if (declared > MAX_BODY_BYTES) return NextResponse.json({ error: "too large" }, { status: 413 });
  const text = await request.text();
  if (text.length > MAX_BODY_BYTES)
    return NextResponse.json({ error: "too large" }, { status: 413 });
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return NextResponse.json({ error: "not JSON" }, { status: 400 });
  }
}

/** Pass the API's answer on, keeping its status and nothing else of its headers. */
export async function relay(response: Response): Promise<NextResponse> {
  const body = await response.text();
  return new NextResponse(body || null, {
    status: response.status,
    headers: { "content-type": "application/json", "cache-control": "private, no-store" },
  });
}

export function failed(error: unknown): NextResponse {
  if (error instanceof AccountError) {
    return NextResponse.json({ error: error.message }, { status: error.status });
  }
  throw error;
}

export const NO_STORE = { "cache-control": "private, no-store" };
