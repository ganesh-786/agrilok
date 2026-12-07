// A read must finish its body within the same budget as its connection. Keeping
// this transport independent of Next.js also lets stalled upstreams be tested.
export const API_READ_TIMEOUT_MS = 5_000;

export class ApiUnavailableError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "ApiUnavailableError";
  }
}

/**
 * The system reason a request failed, such as ECONNREFUSED or ENOTFOUND.
 *
 * Node's fetch throws a bare "fetch failed" and keeps the reason in `cause`.
 * Without it every failure reads the same in the server log, and a missing API
 * address cannot be told apart from a crashed API (the live site in December
 * 2026). Only the code is kept: it never carries the question or a token.
 */
export function failureReason(error: unknown): string {
  const cause = (error as { cause?: { code?: unknown } } | null)?.cause;
  if (cause && typeof cause.code === "string") return cause.code;
  return error instanceof Error ? error.name : "unknown";
}

export async function readApiJson<T>(
  url: string,
  init: RequestInit,
  timeoutMs = API_READ_TIMEOUT_MS,
): Promise<T | null> {
  const deadline = AbortSignal.timeout(timeoutMs);
  const signal = init.signal ? AbortSignal.any([init.signal, deadline]) : deadline;
  try {
    const response = await fetch(url, { ...init, signal });
    if (response.status === 404) return null;
    if (!response.ok) throw new ApiUnavailableError(`the API answered ${response.status}`);
    return (await response.json()) as T;
  } catch (error) {
    const failure =
      error instanceof ApiUnavailableError
        ? error
        : new ApiUnavailableError(
            deadline.aborted
              ? "the API read timed out"
              : `the API read could not be completed (${failureReason(error)})`,
          );
    // Pages catch this and show their "not available" state, so this line is
    // the only place the reason is ever recorded.
    console.warn(`api read: ${failure.message}`);
    throw failure;
  }
}
