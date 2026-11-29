# ADR-0017: Keep progress with an optional anonymous account

- **Status:** Accepted
- **Date:** 2026-11-28
- **Deciders:** @ganesh-786
- **Supersedes / Superseded by:** none. It narrows "No account. The exam profile is one cookie" in PRODUCT.md: there is still no account a student must make, and none that holds a name, phone or email.

## Context

Practice progress (answers, spaced review, saved questions) has lived only in
the browser's localStorage. That loses a student's preparation in three
ordinary ways: clearing browser data, a browser that clears script storage by
itself after a while without a visit, and a phone that is replaced. An exam
that may come round once in several years makes that loss expensive.

The forces:

- **Free tier.** Supabase's free database is about 500 MB and its free Auth
  counts monthly active users. Progress must be bounded per student.
- **Privacy rule 7.** No personal data may reach the model, and the project
  promises "no name, phone or email". Any account must work without them.
- **Rural, offline use.** The device must stay the record: no screen may wait
  for a server, and practice must work with no connection at all.
- **Free hosting sleeps.** The API on Render's free tier sleeps when idle, so
  anything that calls it must tolerate a long first response.
- **Security.** Content security policy is `connect-src 'self'`; the browser
  never calls another origin. The Data API on the Supabase project is off.

## Options considered

### Option A - stay device-only

No server state. Costs nothing and leaks nothing, but every loss above stays
possible, and nothing can ever move between devices.

### Option B - a required account (email or phone)

What most study apps do. It gives cross-device sync at once, but it asks every
student for personal data, breaks "no account", puts a form in front of the
first study session, and SMS sign-in is not free.

### Option C - an optional anonymous Supabase account, held by the web server

The student turns on "Keep my progress". The web server makes an anonymous
Supabase account (no name, phone or email), keeps its session in httpOnly
cookies scoped to `/api/me`, and copies the device's progress and finished
mock tests to the API, which stores them under row-level security. The device
remains the record and merges with the copy on each page.

Cost: an anonymous account can be reached only from the browser that holds its
cookies, until a way to link an email or a device is added. It protects against
the browser dropping its script storage, not yet against losing the phone.

### Option D - the browser talks to Supabase directly with the JS client

Supabase's usual pattern. It needs the Data API turned on, the project's
origin in `connect-src`, a 50 kB client in the bundle, and tokens readable by
page script. Rejected for those four reasons.

## Decision

Offer Option C, off by default.

- The web server signs a student in anonymously only when they ask, and never
  stores a token where page script can read it.
- The API verifies the Supabase token by the kind of key its header names:
  ES256, RS256 or EdDSA against the project's published keys, HS256 against
  the legacy shared secret if one is set, anything else refused. The real
  project issues ES256 while keeping its legacy secret (2026-11-28); the
  first version checked HS256 only whenever a secret was set, and refused
  every real student. The API acts for the student only inside
  one transaction as the `agrilok_student` role with `agrilok.student_id` set.
  That role cannot bypass row-level security (migration 0011).
- FORCE applies the policies to the tables' owner as well, but only to an
  owner without BYPASSRLS. On the local database that holds. **On Supabase
  the API connects as `postgres`, which has BYPASSRLS** (measured
  2026-11-28), so a query made without switching role would see every row
  there. The guarantee is therefore the switch itself: every student query
  goes through `as_student` in `apps/api/src/agrilok_api/students.py`, and
  each also filters by `student_id()`. A new student query that skips
  `as_student` is a blocking bug.
- Each row carries its exam level. A syllabus stored for one level is refused
  for the other (409), as everywhere else (CONTRIBUTING.md ground rule 4).
- Progress is a bounded copy of the device record (256 kB per syllabus, 5,000
  answers); finished mock tests are append-only, 50 per syllabus on the device.
- "Delete the kept copy" deletes every row for the account and signs the
  browser out. The device's own progress stays. It is final for that account:
  a marker is left (migration 0012) and the database refuses any later write,
  because an access token outlives the sign-out and a save already on its way
  used to write the row back (found 2026-11-28).
- In production the `/v1/me` routes, like `/ask`, accept only requests that
  carry the internal token, so only the web server can reach them.

## Consequences

### Good

- A browser that drops its storage gets the student's progress back on the
  next visit (tested in `tests/e2e/mock-history.spec.ts`).
- The tables are safe if the Supabase Data API is turned on later: the Data
  API roles are revoked and have no policy.
- The account id is the foundation for linking an email or a second device
  later without moving any data.

### Bad

- The anonymous account cannot be opened from a second device. The screen
  says so plainly; it must not be described as a backup of the phone.
- Supabase limits anonymous sign-ins per IP address, and every sign-in comes
  from the web server's address. The limit in the project's Auth settings must
  be raised before launch, and abuse would then need CAPTCHA, which needs a
  third-party script and a CSP change.
- Anonymous users count towards Supabase's monthly active users and stay in
  `auth.users` after "delete the kept copy". A scheduled clean-up of anonymous
  users with no rows is follow-on work.
- Sync waits on a free API that sleeps; the first copy of a session can take a
  minute. Nothing waits for it, but a student who closes the tab at once may
  find the copy one change behind.

### Neutral

- Before launch: enable anonymous sign-ins in Supabase Auth, run migrations
  0011 and 0012 on the project (0012 before the API that uses it), set `SUPABASE_URL` (and optionally `SUPABASE_JWT_SECRET`,
  for HS256 tokens) for the API, and `SUPABASE_URL` and `SUPABASE_ANON_KEY` for
  the web server.
- The RLS tests (`infra/tests/test_student_rls.py`) run on the local Postgres.
  The same checks ran against the real project on 2026-11-28 (16 of 16, in a
  transaction that was rolled back), and so did a full sign-in, save, read,
  isolation and delete through the production build.

## Verification

This decision was wrong if any of these is seen:

- a request in the API logs that read or changed a row of another account
  (the RLS tests failing would show it first);
- the Supabase database passing 400 MB, or monthly active users passing the
  free limit, while fewer than a few thousand students keep progress;
- students reading "keep my progress" as a cross-device backup in usability
  sessions, and losing progress because of it.

## References

- Black-box probe of 2026-11-28 (rate-limit bypass, NUL bytes, double decode)
- `infra/migrations/0011_student_progress.sql`
- `apps/api/src/agrilok_api/accounts.py`, `students.py`
- `apps/web/lib/account.ts`, `lib/client/sync.ts`, `lib/sync.ts`
