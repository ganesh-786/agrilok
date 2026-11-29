import "server-only";

// Server-side configuration. None of this reaches the browser: the web server
// calls the API on the student's behalf, so the API address and the internal
// token stay on the server (CONTRIBUTING.md ground rule 5).
export const API_URL = (process.env.AGRILOK_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
export const INTERNAL_TOKEN = process.env.API_INTERNAL_TOKEN ?? "";
// On Vercel, where the variable may not be set, the project's own address is used.
const VERCEL_URL = process.env.VERCEL_PROJECT_PRODUCTION_URL;
export const SITE_URL = (
  process.env.NEXT_PUBLIC_SITE_URL ||
  (VERCEL_URL ? `https://${VERCEL_URL}` : "http://localhost:3000")
).replace(/\/$/, "");
export { REPO_URL } from "@/lib/repo";

// Supabase Auth, for students who choose to keep their progress (ADR-0017).
// The publishable ("anon") key is not a secret by Supabase's design, but it
// stays here anyway: the browser never talks to Supabase, the web server does,
// so the content security policy keeps `connect-src 'self'`. Both unset: no
// accounts, and progress stays on each device as before.
export const SUPABASE_URL = (process.env.SUPABASE_URL ?? "").trim().replace(/\/$/, "");
export const SUPABASE_ANON_KEY = (process.env.SUPABASE_ANON_KEY ?? "").trim();
export const ACCOUNTS_ENABLED = SUPABASE_URL !== "" && SUPABASE_ANON_KEY !== "";

// New anonymous accounts per client address (lib/signup-limit.ts). The
// defaults suit one student per address; a school lab behind one shared
// address may need the hourly figure raised. Anything not a whole number
// above zero keeps the default.
function positive(name: string, fallback: number): number {
  const value = Number(process.env[name]);
  return Number.isInteger(value) && value > 0 ? value : fallback;
}
export const SIGNUPS_PER_HOUR = positive("SIGNUP_LIMIT_PER_HOUR", 3);
export const SIGNUPS_PER_DAY = positive("SIGNUP_LIMIT_PER_DAY", 10);
