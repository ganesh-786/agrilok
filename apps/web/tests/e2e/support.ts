import questions from "../fixtures/ask-questions.json";

// Where the app under test is. The runner (scripts/test-e2e.mjs) starts it on
// E2E_PORT, so the tests can run beside a development server that already
// holds port 3000.
export const origin = `http://127.0.0.1:${process.env.E2E_PORT ?? "3000"}`;

/** The questions the stand-in answer service knows (tests/fixtures/api-stub.mjs). */
export const QUESTIONS = questions;

/**
 * Every question the web server sent to the stand-in answer service so far.
 * Null when the tests were started without the runner, with no stand-in.
 */
export async function askedOfService(): Promise<{ question: string; level: string }[] | null> {
  const stub = process.env.E2E_API_STUB_URL;
  if (!stub) return null;
  const response = await fetch(`${stub}/__asked`);
  return (await response.json()) as { question: string; level: string }[];
}
