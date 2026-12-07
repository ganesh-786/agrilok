import Link from "next/link";

import { api } from "@/lib/api";
import type { ExamContext } from "@/lib/contracts";
import { readyForContext } from "@/lib/ready-answers";

// Questions answered once, ahead of time, for everyone (ADR-0004, layer 1).
//
// A new question takes about three seconds: the answer is written and then
// checked against the source before it is shown. One of these opens its
// stored answer at once. Typing the same words does not reach these answers:
// the answer cache is kept per service group, and these are written for a
// level and province, so they are offered here to tap instead.
//
// Rendered on the server inside a Suspense boundary, so a slow or absent API
// never holds up the study page around the panel.

export async function ReadyAnswers({
  ctx,
  labels,
}: {
  ctx: ExamContext;
  labels: { title: string; verified: string; pending: string };
}) {
  const all = await api.commonQuestions(ctx.level).catch(() => null);
  const ready = readyForContext(all ?? [], ctx).slice(0, 5);
  if (!ready.length) return null;
  return (
    <section className="space-y-2" data-testid="ask-ready">
      <h3 className="text-small font-semibold">{labels.title}</h3>
      <ul className="space-y-1.5">
        {ready.map((q) => (
          <li key={q.id}>
            <Link
              href={`/answers/${encodeURIComponent(q.id)}`}
              className="link inline-flex min-h-11 flex-col justify-center text-small"
            >
              <span>{q.question}</span>
              {/* Rule 2: a pending answer is never shown as checked. */}
              <span className="text-caption text-ink-3">
                {q.review.state === "verified" ? labels.verified : labels.pending}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
