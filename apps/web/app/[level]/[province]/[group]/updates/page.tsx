import type { Metadata } from "next";
import Link from "next/link";

import { ExternalLink, Info } from "@/components/Icons";
import { BoardSection } from "@/components/study/BoardSection";
import { NoticeRow } from "@/components/study/NoticeRow";
import { ChipLinks, EmptyState, PageHeader } from "@/components/ui/Blocks";
import { commissionSites } from "@/content/taxonomy";
import type { BoardKind } from "@/lib/board";
import type { NoticeKind } from "@/lib/contracts";
import { noticesFor, officialBoardFor } from "@/lib/data";
import { nepalToday } from "@/lib/dates";
import { checkOfficialLink } from "@/lib/official-links";
import { loadStudyContext, type ContextParams } from "@/lib/study-context";

const KINDS = ["all", "vacancy", "exam", "syllabus", "policy", "result"] as const;
type KindFilter = (typeof KINDS)[number];

type Search = { kind?: string; scope?: string };

function isKind(value: string | undefined): value is KindFilter {
  return !!value && (KINDS as readonly string[]).includes(value);
}

export async function generateMetadata({ params }: { params: ContextParams }): Promise<Metadata> {
  const { t } = await loadStudyContext(params);
  return { title: t.updates.title };
}

export default async function UpdatesPage({
  params,
  searchParams,
}: {
  params: ContextParams;
  searchParams: Promise<Search>;
}) {
  // Notices belong to a level and a commission, not to a syllabus, so this
  // page works for every exam, including one whose syllabus is not in the
  // library yet.
  const { ctx, base, lang, t } = await loadStudyContext(params);
  const query = await searchParams;
  const kind: KindFilter = isKind(query.kind) ? query.kind : "all";
  const scope = query.scope === "all" ? "all" : "mine";
  const queryFor = (nextKind: KindFilter, nextScope: string) => {
    const search = new URLSearchParams();
    if (nextKind !== "all") search.set("kind", nextKind);
    if (nextScope !== "mine") search.set("scope", nextScope);
    const text = search.toString();
    return `${base}/updates${text ? `?${text}` : ""}`;
  };

  // A commission whose board is read shows only its real notices. The demo
  // examples are for commissions we do not read yet, and say so; real and
  // example notices never share a list.
  const board = await officialBoardFor(ctx);

  if (board) {
    const present = new Set<BoardKind>(board.notices.map((n) => n.kind));
    const chips = KINDS.filter((k) => k === "all" || present.has(k as BoardKind));
    const shown =
      kind === "all" ? board.notices : board.notices.filter((n) => n.kind === (kind as BoardKind));
    return (
      <div className="wrap">
        <PageHeader title={t.updates.title} lead={t.updates.lead} />
        <div className="space-y-5">
          {chips.length > 2 ? (
            <div className="min-w-0 space-y-1">
              <h2 className="text-caption font-semibold text-ink-2">{t.updates.kindLabel}</h2>
              <ChipLinks
                label={t.updates.kindLabel}
                items={chips.map((item) => ({
                  href: queryFor(item, "mine"),
                  label: t.updates.kinds[item],
                  active: item === kind,
                }))}
              />
            </div>
          ) : null}
          <BoardSection board={{ ...board, notices: shown }} level={ctx.level} t={t} lang={lang} />
        </div>
      </div>
    );
  }

  const site = checkOfficialLink(commissionSites[ctx.province]);
  const views = noticesFor(ctx, nepalToday()).filter((view) => {
    if (scope === "mine" && view.relevance !== "mine") return false;
    return kind === "all" || view.notice.kind === (kind as NoticeKind);
  });

  return (
    <div className="wrap">
      <PageHeader title={t.updates.title} lead={t.updates.lead} />
      <div className="space-y-5">
        <div
          className="flex items-start gap-3 rounded-lg border border-line bg-sunken px-4 py-3"
          role="note"
        >
          <Info className="mt-0.5 h-5 w-5 shrink-0 text-ink-2" aria-hidden="true" />
          <p className="min-w-0 text-small text-ink-2">
            {t.updates.board.notRead}{" "}
            {site.ok ? (
              <a
                href={site.href}
                target="_blank"
                rel="noopener noreferrer"
                className="link inline-flex items-center gap-1 font-semibold"
              >
                {t.context.commissionSite}
                <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                <span className="sr-only">{t.common.externalHint}</span>
              </a>
            ) : null}
          </p>
        </div>

        <div className="flex flex-wrap items-start gap-x-10 gap-y-3">
          <div className="min-w-0 space-y-1">
            <h2 className="text-caption font-semibold text-ink-2">{t.updates.kindLabel}</h2>
            <ChipLinks
              label={t.updates.kindLabel}
              items={KINDS.map((item) => ({
                href: queryFor(item, scope),
                label: t.updates.kinds[item],
                active: item === kind,
              }))}
            />
          </div>
          <div className="min-w-0 space-y-1">
            <h2 className="text-caption font-semibold text-ink-2">{t.updates.scopeLabel}</h2>
            <ChipLinks
              label={t.updates.scopeLabel}
              items={(["mine", "all"] as const).map((item) => ({
                href: queryFor(kind, item),
                label: t.updates.scopes[item],
                active: item === scope,
              }))}
            />
          </div>
        </div>

        <section aria-labelledby="examples-title" className="min-w-0">
          <h2 id="examples-title" className="text-title">
            {t.updates.board.examplesTitle}
          </h2>
          <p className="mb-3 mt-1 text-small text-ink-2">{t.updates.board.examplesLead}</p>
          {views.length ? (
            <ul
              className="divide-y divide-line border-y border-line"
              aria-labelledby="examples-title"
            >
              {views.map((view) => (
                <li key={view.notice.id}>
                  <NoticeRow
                    view={view}
                    href={`${base}/updates/${encodeURIComponent(view.notice.id)}`}
                    t={t}
                    lang={lang}
                  />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState title={t.updates.empty}>
              <Link href={`${base}/updates`} className="link font-semibold">
                {t.updates.showAll}
              </Link>
            </EmptyState>
          )}
          <p className="mt-6 max-w-prose text-small text-ink-2">{t.updates.uncheckedNote}</p>
        </section>
      </div>
    </div>
  );
}
