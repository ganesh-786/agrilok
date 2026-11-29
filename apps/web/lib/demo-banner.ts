// Whether the band saying "this is demo content" shows on study pages.
//
// The owner turned it off while the app runs only on developers' machines
// (2026-10-01), and wants it on before anyone else can reach a build that
// still serves demo content (2026-11-25). Relying on someone to set a variable
// at deploy time is how a public site ends up showing demo material as if it
// were real, so the request itself decides: a visitor on a public address
// sees the band unless AGRILOK_DEMO_BANNER=0 says, on purpose, not to.

/** Addresses that only the machine or its local network can reach. */
function isLocalHost(host: string): boolean {
  const raw = host.trim().toLowerCase();
  // "[::1]:3000" is an IPv6 address and a port; "localhost:3000" a name and a port.
  const bracketed = raw.match(/^\[(.*)\](?::\d+)?$/);
  const name = bracketed ? bracketed[1]! : raw.replace(/:\d+$/, "");
  if (name === "localhost" || name.endsWith(".localhost") || name.endsWith(".local")) return true;
  if (name === "::1" || name === "0.0.0.0") return true;
  const parts = name.split(".").map(Number);
  if (parts.length !== 4 || parts.some((p) => !Number.isInteger(p) || p < 0 || p > 255)) {
    return false;
  }
  const [a, b] = parts as [number, number, number, number];
  return a === 127 || a === 10 || (a === 192 && b === 168) || (a === 172 && b >= 16 && b <= 31);
}

export function showDemoBanner(setting: string | undefined, host: string | null): boolean {
  if (setting === "1") return true;
  if (setting === "0") return false;
  // No host means a request we cannot place: show it rather than risk hiding it.
  return !host || !isLocalHost(host);
}
