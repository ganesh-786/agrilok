import "server-only";

// Server-side configuration. None of this reaches the browser: the web server
// calls the API on the student's behalf, so the API address and the internal
// token stay on the server (CONTRIBUTING.md ground rule 5).
// `||`, not `??`: a variable set to nothing would otherwise make every address
// relative, and every request fail with ERR_INVALID_URL.
export const API_URL = (process.env.AGRILOK_API_URL?.trim() || "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);
// The fallback is right for development and wrong everywhere else: on Vercel
// the address comes from the service binding in vercel.json, and when it is
// missing every API call fails at once with ECONNREFUSED. Said once per
// instance, without the address itself. Not during `next build`, which runs
// in production mode with no API by design.
if (
  !process.env.AGRILOK_API_URL?.trim() &&
  process.env.NODE_ENV === "production" &&
  process.env.NEXT_PHASE !== "phase-production-build"
) {
  console.error(
    "config: AGRILOK_API_URL is not set, so the API is looked for on 127.0.0.1:8000. " +
      "On Vercel it comes from the service binding; check the deployment's environment.",
  );
}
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
