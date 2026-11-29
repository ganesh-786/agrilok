"use client";

import { Trend } from "@/components/Icons";
import { Panel, Skeleton } from "@/components/ui/Blocks";
import { Tag } from "@/components/ui/Tag";
import { useProgress } from "@/lib/client/progress";
import { fmt, formatDateTime, localDigits } from "@/lib/format";
import type { Dictionary, Lang } from "@/lib/i18n";
import { mockTrend, share, sortMocks } from "@/lib/practice";

const SHOWN = 5;

/**
 * Finished mock tests for this exam, newest first: score, share of the marks
 * and time taken. The share is what compares across attempts, because a
 * scaled-down demo mock and a full paper have different marks.
 */
export function MockHistory({
  syllabusId,
  labels,
  lang,
}: {
  syllabusId: string;
  labels: Dictionary["practice"]["history"];
  lang: Lang;
}) {
  const progress = useProgress(syllabusId);
  const mocks = progress ? sortMocks(progress.mocks ?? []) : [];
  const trend = mockTrend(mocks);
  const percent = (value: number) => localDigits(Math.round(value * 100), lang);
  const clock = (seconds: number) =>
    `${localDigits(Math.floor(seconds / 60), lang)}:${localDigits(
      String(seconds % 60).padStart(2, "0"),
      lang,
    )}`;

  return (
    <Panel id="mock-history" level={2} icon={<Trend className="h-5 w-5" />} title={labels.title}>
      {progress === null ? (
        <Skeleton lines={3} />
      ) : !trend ? (
        <p className="text-small text-ink-2">{labels.none}</p>
      ) : (
        <>
          <p className="num text-small text-ink-2">
            {fmt(
              labels.summary,
              {
                n: trend.attempts,
                best: percent(trend.bestShare),
                last: percent(share(trend.latest)),
              },
              lang,
            )}
          </p>
          <ol className="mt-3 divide-y divide-line" data-testid="mock-history">
            {mocks.slice(0, SHOWN).map((m) => (
              <li key={m.id} className="flex items-start justify-between gap-3 py-2.5 text-small">
                <span className="min-w-0">
                  <span className="block text-ink">{formatDateTime(m.submittedAt, lang)}</span>
                  <span className="num block text-caption text-ink-3">
                    {fmt(
                      labels.row,
                      { net: m.net, out: m.outOf, n: m.questionCount, t: clock(m.secondsUsed) },
                      lang,
                    )}
                  </span>
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1">
                  <span className="num font-semibold text-ink">{percent(share(m))}%</span>
                  {m.timedOut ? <Tag tone="warning">{labels.timeUp}</Tag> : null}
                </span>
              </li>
            ))}
          </ol>
          {mocks.length > SHOWN ? (
            <p className="mt-2 text-caption text-ink-3">
              {fmt(labels.more, { n: mocks.length - SHOWN }, lang)}
            </p>
          ) : null}
        </>
      )}
    </Panel>
  );
}
