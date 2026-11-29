/**
 * The address a proxy we run behind saw, never one the browser wrote.
 *
 * The leftmost X-Forwarded-For entry is whatever the client sent. Keying the
 * API's rate limit on it let anyone rotate it and get a fresh limit on every
 * question, which spends the shared free-tier quota for every student. Vercel's
 * own header comes first, and only on Vercel: anywhere else it is one more
 * header a client may write. Otherwise the rightmost entry, the one the nearest
 * proxy appended. That needs a proxy: with none in front, every one of these
 * headers is the client's own, and no address can be trusted.
 */
export function clientAddress(
  h: Pick<Headers, "get">,
  onVercel = process.env.VERCEL === "1",
): string {
  const vercel = onVercel && h.get("x-vercel-forwarded-for")?.split(",")[0]?.trim();
  if (vercel) return vercel;
  const forwarded = h
    .get("x-forwarded-for")
    ?.split(",")
    .map((part) => part.trim())
    .filter(Boolean);
  return forwarded?.at(-1) || h.get("x-real-ip")?.trim() || "unknown";
}
