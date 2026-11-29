// Whether the prototype's own notes may answer when the answer service cannot
// be reached.
//
// In development and in the browser tests they may, so the screens can be used
// without the service. On a deployed site they must not: a student who asks a
// real question must get a real answer or be told to try again, never a demo
// answer in its place (owner's decision, 2026-11-29). Off in production unless
// AGRILOK_DEMO_ANSWERS=1 says so on purpose.
export function demoAnswersAllowed(
  setting: string | undefined,
  nodeEnv: string | undefined,
): boolean {
  if (setting === "1") return true;
  if (setting === "0") return false;
  return nodeEnv !== "production";
}
