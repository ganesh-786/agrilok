import type { Metadata } from "next";
import Link from "next/link";

import { ChevronDown, ExternalLink } from "@/components/Icons";
import { Breadcrumbs } from "@/components/shell/Breadcrumbs";
import { EmptyState, PageHeader } from "@/components/ui/Blocks";
import { Tag } from "@/components/ui/Tag";
import { fmt, formatDate } from "@/lib/format";
import { checkOfficialLink } from "@/lib/official-links";
import { pastPapersFor } from "@/lib/past-papers";
import { loadStudyContext, type ContextParams } from "@/lib/study-context";

export async function generateMetadata({ params }: { params: ContextParams }): Promise<Metadata> {
  const { t } = await loadStudyContext(params);
  return { title: t.practice.realPaper.title };
}

// A real paper does not depend on this exam's syllabus being in the library,
// so it opens for every exam at the paper's level, and says when the paper
// came from another commission. The answer is a native disclosure: it works
// without JavaScript and is operated by keyboard like any other control.
export default async function PastPaperPage({ params }: { params: ContextParams }) {
  const { ctx, base, lang, t } = await loadStudyContext(params);
  const r = t.practice.realPaper;
  const papers = pastPapersFor(ctx.level);

  return (
    <div className="wrap">
      <Breadcrumbs
        label={t.nav.breadcrumb}
        trail={[
          { href: base, label: t.nav.home },
          { href: `${base}/practice`, label: t.nav.practice },
        ]}
        current={r.title}
      />
      <PageHeader plain title={r.title} lead={papers.length ? r.lead : undefined} />
      {papers.length === 0 ? (
        <EmptyState title={fmt(r.none, { level: t.levels[ctx.level].short }, lang)}>
          <Link href={`${base}/practice`} className="link font-semibold">
            {r.back}
          </Link>
        </EmptyState>
      ) : (
        papers.map((paper) => {
          const check = checkOfficialLink(paper.checkedAgainst);
          const checkedOn = paper.questions[0]?.checkedOn ?? null;
          return (
            <section key={paper.id} aria-labelledby={`paper-${paper.id}`} className="mt-2">
              <div className="card p-5 sm:p-6">
                <h2 id={`paper-${paper.id}`} className="text-title">
                  {paper.title}
                </h2>
                <p className="mt-2 flex flex-wrap items-center gap-2 text-small text-ink-2">
                  <Tag tone="success">
                    {fmt(r.checked, { date: formatDate(checkedOn, lang) }, lang)}
                  </Tag>
                  <span className="num">{fmt(r.count, { n: paper.questions.length }, lang)}</span>
                  {check.ok ? (
                    <a
                      href={check.href}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="link inline-flex items-center gap-1"
                    >
                      {r.checkedAgainst}
                      <ExternalLink className="h-3.5 w-3.5" />
                      <span className="sr-only">{t.common.externalHint}</span>
                    </a>
                  ) : null}
                </p>
                {paper.province && paper.province !== ctx.province ? (
                  <p className="mt-3 rounded-lg bg-sunken px-4 py-3 text-small text-ink-2">
                    {r.otherCommission}
                  </p>
                ) : null}
              </div>
              <ol className="mt-4 space-y-3" aria-labelledby={`paper-${paper.id}`}>
                {paper.questions.map((q) => (
                  <li key={q.id} className="card px-5 py-4" data-testid="past-question">
                    <p className="text-caption font-semibold text-ink-3">
                      {fmt(r.question, { n: q.number }, lang)}
                    </p>
                    <p lang="ne" className="mt-1 font-serif text-lead leading-relaxed text-ink">
                      {q.question}
                    </p>
                    <details className="group mt-3">
                      <summary className="btn btn-secondary btn-sm inline-flex cursor-pointer list-none items-center gap-1.5 [&::-webkit-details-marker]:hidden">
                        {r.show}
                        <ChevronDown className="h-4 w-4 transition-transform group-open:rotate-180 motion-reduce:transition-none" />
                      </summary>
                      <div className="mt-3 rounded-lg border-l-4 border-success bg-success-tint px-4 py-3">
                        <p className="text-caption font-semibold text-ink-2">{r.answer}</p>
                        <p lang="ne" className="mt-1 font-semibold text-ink">
                          {q.answer}
                        </p>
                      </div>
                    </details>
                  </li>
                ))}
              </ol>
            </section>
          );
        })
      )}
    </div>
  );
}
