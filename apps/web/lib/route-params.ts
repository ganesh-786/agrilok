/**
 * A dynamic route segment, decoded once, or null when it is not valid
 * percent-encoding.
 *
 * Next.js hands route params over still encoded but search params already
 * decoded. Decoding a search param a second time turned `?topic=%25` (a cut
 * link, or a pasted Devanagari address that lost a byte) into a URIError and a
 * 500 page. Search params need no decoding at all; route params go through
 * here, and a malformed one is simply a page that does not exist.
 */
export function decodeSegment(raw: string): string | null {
  try {
    return decodeURIComponent(raw);
  } catch {
    return null;
  }
}
