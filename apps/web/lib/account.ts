import "server-only";

import { cookies } from "next/headers";

import {
  ACCOUNTS_ENABLED,
  API_URL,
  INTERNAL_TOKEN,
  SUPABASE_ANON_KEY,
  SUPABASE_URL,
} from "@/lib/config";

// The student's anonymous Supabase session, held by the web server (ADR-0017).
//
// The browser never sees a token: both live in httpOnly cookies scoped to
// /api/me, the only routes that use them, so no page script and no other
// route can read them. Supabase is called from here, never from the browser.
// The account has no name, phone or email; nothing is sent to Supabase but
// the request to make one.

const ACCESS = "agrilok_sa";
const REFRESH = "agrilok_sr";
const COOKIE_PATH = "/api/me";
// Browsers cap a cookie's life at 400 days; Supabase refresh tokens rotate on
// every use, so an active student never reaches it.
const REFRESH_MAX_AGE = 400 * 24 * 60 * 60;

type Session = { access_token: string; refresh_token: string; expires_in: number };

export class AccountError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function cookieOptions(maxAge: number) {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax" as const,
    path: COOKIE_PATH,
    maxAge,
  };
}

async function keep(session: Session): Promise<void> {
  const jar = await cookies();
  jar.set(ACCESS, session.access_token, cookieOptions(Math.max(60, session.expires_in)));
  jar.set(REFRESH, session.refresh_token, cookieOptions(REFRESH_MAX_AGE));
}

export async function forget(): Promise<void> {
  const jar = await cookies();
  jar.set(ACCESS, "", cookieOptions(0));
  jar.set(REFRESH, "", cookieOptions(0));
}

async function auth(path: string, init: { body?: unknown; bearer?: string }): Promise<Response> {
  try {
    return await fetch(`${SUPABASE_URL}/auth/v1${path}`, {
      method: "POST",
      cache: "no-store",
      // `apikey` is all Auth needs to sign in or refresh. Authorization goes
      // only with a student's own token (sign-out): the newer publishable
      // keys (sb_publishable_...) are not JWTs and do not belong in it.
      headers: {
        apikey: SUPABASE_ANON_KEY,
        ...(init.bearer ? { authorization: `Bearer ${init.bearer}` } : {}),
        "content-type": "application/json",
      },
      body: JSON.stringify(init.body ?? {}),
      signal: AbortSignal.timeout(10_000),
    });
  } catch {
    throw new AccountError(503, "Supabase did not respond");
  }
}

async function sessionFrom(response: Response): Promise<Session> {
  if (response.status === 429) throw new AccountError(429, "too many sign-ins");
  if (!response.ok) throw new AccountError(502, `Supabase answered ${response.status}`);
  const body = (await response.json()) as Partial<Session>;
  if (!body.access_token || !body.refresh_token) throw new AccountError(502, "no session");
  return {
    access_token: body.access_token,
    refresh_token: body.refresh_token,
    expires_in: body.expires_in ?? 3600,
  };
}

/** Make an anonymous account and keep its session. Supabase must allow anonymous sign-ins. */
export async function startAccount(): Promise<void> {
  if (!ACCOUNTS_ENABLED) throw new AccountError(503, "accounts are not set up");
  await keep(await sessionFrom(await auth("/signup", { body: { data: {} } })));
}

export async function hasAccount(): Promise<boolean> {
  return !!(await cookies()).get(REFRESH)?.value;
}

/** Seconds until the token expires, read without verifying it: the API verifies. */
function secondsLeft(token: string): number {
  try {
    const payload = JSON.parse(Buffer.from(token.split(".")[1] ?? "", "base64url").toString());
    return typeof payload.exp === "number" ? payload.exp - Date.now() / 1000 : 0;
  } catch {
    return 0;
  }
}

async function accessToken(forceRefresh = false): Promise<string> {
  const jar = await cookies();
  const access = jar.get(ACCESS)?.value;
  if (!forceRefresh && access && secondsLeft(access) > 60) return access;
  const refresh = jar.get(REFRESH)?.value;
  if (!refresh) throw new AccountError(401, "no account");
  const response = await auth("/token?grant_type=refresh_token", {
    body: { refresh_token: refresh },
  });
  if (response.status === 400 || response.status === 401) {
    // The refresh token was revoked or already used up: the account is gone
    // from this browser. Say so; the device's own progress is untouched.
    await forget();
    throw new AccountError(401, "the account is no longer signed in");
  }
  const session = await sessionFrom(response);
  await keep(session);
  return session.access_token;
}

/** Call the API as the signed-in student, refreshing the token once if it was refused. */
export async function asStudent(path: string, init: RequestInit = {}): Promise<Response> {
  if (!ACCOUNTS_ENABLED) throw new AccountError(503, "accounts are not set up");
  const call = async (token: string) => {
    try {
      return await fetch(`${API_URL}${path}`, {
        ...init,
        cache: "no-store",
        headers: {
          accept: "application/json",
          ...(init.body ? { "content-type": "application/json" } : {}),
          ...(INTERNAL_TOKEN ? { "x-agrilok-internal": INTERNAL_TOKEN } : {}),
          authorization: `Bearer ${token}`,
        },
        signal: AbortSignal.timeout(20_000),
      });
    } catch {
      throw new AccountError(503, "the API did not respond");
    }
  };
  let response = await call(await accessToken());
  if (response.status === 401) response = await call(await accessToken(true));
  if (response.status === 410) {
    // The account was deleted, from another tab or in a request whose answer
    // never arrived. Keeping its cookies would show "kept" for a copy that is gone.
    await forget();
    throw new AccountError(401, "the account was deleted");
  }
  return response;
}

/**
 * Delete what the account saved, then end the session in Supabase and here.
 * If the delete fails the student stays signed in, so they can try again: a
 * session dropped first would leave the copy with no way to reach it.
 */
export async function endAccount(): Promise<{ progress: number; mock_attempts: number }> {
  const response = await asStudent("/v1/me/data", { method: "DELETE" });
  if (!response.ok) throw new AccountError(response.status, "could not delete");
  const deleted = (await response.json()) as { progress: number; mock_attempts: number };
  const token = (await cookies()).get(ACCESS)?.value;
  if (token) await auth("/logout?scope=local", { bearer: token }).catch(() => undefined);
  await forget();
  return deleted;
}
