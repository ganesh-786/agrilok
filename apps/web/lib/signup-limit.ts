// How often one address may make a new anonymous account (ADR-0017).
//
// Every sign-up reaches Supabase from this server, so Supabase sees one
// address for all students, and its anonymous sign-in limit (30 an hour per
// IP address by default; supabase.com/docs/guides/auth/rate-limits, read
// 2026-11-28) is one bucket shared by everyone. Without a limit here, one
// script that forged a matching Origin emptied that bucket and locked new
// students out of "Keep my progress" (probe of 2026-11-28).
//
// The defaults, 3 an hour and 10 a day, leave most of Supabase's 30 for
// everyone else while one address is busy, and are still far above what one
// student needs: a browser that already has an account is never counted.
// SIGNUP_LIMIT_PER_HOUR and SIGNUP_LIMIT_PER_DAY change them (lib/config.ts).
// There is no global cap on purpose. One script could use up a global cap
// just as easily, so it would only move the lockout here.
//
// Counts live in this process. On one server that is the whole story; on
// several instances or serverless each keeps its own, so the real ceiling is
// higher. Supabase's own per-IP limit, with Sb-Forwarded-For sent with a
// secret key, is the follow-up that holds across instances.

export type Limit = { max: number; seconds: number };

export const HOUR = 60 * 60;
export const DAY = 24 * HOUR;

export function signupLimits(perHour: number, perDay: number): Limit[] {
  return [
    { max: perHour, seconds: HOUR },
    { max: perDay, seconds: DAY },
  ];
}

// Bounded memory: past this many addresses the table is cleared. Forgetting
// counts errs towards letting students in; Supabase's limit still stands.
const MAX_KEYS = 20_000;

export class SignupLimiter {
  private readonly events = new Map<string, number[]>();
  private readonly longest: number;

  constructor(private readonly limits: readonly Limit[]) {
    this.longest = Math.max(...limits.map((l) => l.seconds));
  }

  /** Record a sign-up. Returns seconds to wait if over a limit, else null. */
  hit(key: string, now = Date.now() / 1000): number | null {
    const kept = (this.events.get(key) ?? []).filter((t) => now - t < this.longest);
    for (const { max, seconds } of this.limits) {
      const recent = kept.filter((t) => now - t < seconds);
      if (recent.length >= max) {
        this.events.set(key, kept);
        return Math.max(1, Math.ceil(seconds - (now - recent[0]!)));
      }
    }
    kept.push(now);
    if (!this.events.has(key) && this.events.size >= MAX_KEYS) this.events.clear();
    this.events.set(key, kept);
    return null;
  }
}
