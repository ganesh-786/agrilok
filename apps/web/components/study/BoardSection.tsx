import { Document, ExternalLink, Landmark } from "@/components/Icons";
import { Panel } from "@/components/ui/Blocks";
import { Tag } from "@/components/ui/Tag";
import type { BoardNotice, OfficialBoard } from "@/lib/board";
import type { LevelCode } from "@/lib/contracts";
import { fmt, formatDate } from "@/lib/format";
import type { Dictionary, Lang } from "@/lib/i18n";

const hostOf = (href: string) => new URL(href).hostname.replace(/^www\./, "");

function kindLabel(notice: BoardNotice, t: Dictionary): string {
  return notice.kind === "general" ? t.updates.board.general : t.updates.kinds[notice.kind];
}

/**
 * Real notices from the student's commission. Each row goes straight to the
 * commission's own page: the title is theirs, the date is as they printed it,
 * and nothing is summarised, so there is nothing of ours to check.
 */
export function BoardSection({
  board,
  level,
  t,
  lang,
}: {
  board: OfficialBoard;
  level: LevelCode;
  t: Dictionary;
  lang: Lang;
}) {
  const b = t.updates.board;
  const boardHost = hostOf(board.boardUrl);
  return (
    <Panel id="board-title" level={2} icon={<Landmark className="h-5 w-5" />} title={b.title}>
      {/* The board link sits under the lead, not beside the heading: beside
          it, a Nepali heading wrapped to three lines on a phone. */}
      <p className="max-w-prose text-small text-ink-2">{b.lead}</p>
      <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-small">
        <span className="text-caption text-ink-3">
          {fmt(b.read, { date: formatDate(board.fetchedOn, lang) }, lang)}
        </span>
        <a
          href={board.boardUrl}
          target="_blank"
          rel="noopener noreferrer"
          className="link inline-flex min-h-11 items-center gap-1 font-semibold"
        >
          {b.openBoard}
          <ExternalLink className="h-4 w-4" />
          <span className="sr-only">{t.common.externalHint}</span>
        </a>
      </p>
      {board.notices.length ? (
        <ul
          className="mt-4 divide-y divide-line border-y border-line"
          aria-labelledby="board-title"
        >
          {board.notices.map((notice) => (
            <li key={notice.id} className="py-1">
              <a
                href={notice.url}
                target="_blank"
                rel="noopener noreferrer"
                lang="ne"
                className="row-link group flex min-h-16 min-w-0 items-start gap-3 rounded-lg px-2 py-3 no-underline"
              >
                <span className="min-w-0 flex-1 space-y-1.5">
                  <span className="flex flex-wrap items-center gap-2">
                    <Tag tone="outline">{kindLabel(notice, t)}</Tag>
                    {notice.scope === "technical" ? <Tag tone="neutral">{b.technical}</Tag> : null}
                    {notice.publishedPrinted || notice.publishedAd ? (
                      <span className="text-caption text-ink-3">
                        {notice.publishedPrinted || formatDate(notice.publishedAd, lang)}
                      </span>
                    ) : null}
                  </span>
                  <span className="block font-semibold leading-relaxed text-ink">
                    {notice.title}
                  </span>
                  <span className="block text-caption text-ink-3">
                    {fmt(b.openOn, { host: boardHost }, lang)}
                  </span>
                </span>
                <ExternalLink className="mt-1 h-5 w-5 shrink-0 text-ink-3 group-hover:text-ink" />
                <span className="sr-only">{t.common.externalHint}</span>
              </a>
              {notice.pdfUrl ? (
                <a
                  href={notice.pdfUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="link -mt-1 ml-2 inline-flex min-h-11 items-center gap-1 px-1 text-small font-semibold"
                  aria-label={`${b.pdf}: ${notice.title}`}
                >
                  <Document className="h-4 w-4" />
                  {b.pdf}
                </a>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-4 rounded-lg bg-sunken px-4 py-3 text-small text-ink-2">
          {fmt(b.none, { level: t.levels[level].short }, lang)}
        </p>
      )}
    </Panel>
  );
}
