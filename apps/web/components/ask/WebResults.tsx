import { ExternalLink, Globe, Landmark, Shield } from "@/components/Icons";
import { OfficialSearch } from "@/components/ask/OfficialSearch";
import { Tag } from "@/components/ui/Tag";
import { fmt, formatDate, formatDateTime, localDigits } from "@/lib/format";
import type { Dictionary, Lang } from "@/lib/i18n";
import type { AskResponse } from "@/lib/types";
import { nextStepAfter, type WebPageView } from "@/lib/web-results";

// What follows "not answered": web pages the API found, a plain statement
// that the web was not searched, or the link that opens a search when there
// are no pages to show (ADR-0014, ADR-0015).
//
// The pages are not an answer and not agrilok's content. Nothing on them was
// written or checked here, so they carry neither of the two review states,
// and the lead says so in words. Their text arrives from outside and is shown
// as text only.
//
// Each page says two things about itself. Whether it is a government site or
// another website, in words and with its own icon. And how closely it matches
// the question, as the search service scored it. That score is drawn in ink,
// never in the green that means "checked" elsewhere in the app: a page that
// matches well is not a page that is right, and the note under the lead says
// so.
//
// It is kept short on purpose. The API sends only pages that match the
// question closely, one from each site, each with a line or two of extract.
// The first few are shown and the rest wait behind a disclosure that needs no
// script, so what follows a refusal can be taken in at a glance.

type Labels = Dictionary["webResults"];

// How many pages are shown before the rest are folded away.
const SHOWN_FIRST = 3;

const BARS = { high: 3, medium: 2, low: 1 } as const;
const BAR_HEIGHTS = ["h-1.5", "h-2.5", "h-3.5"];

function Match({
  match,
  labels,
  lang,
}: {
  match: NonNullable<WebPageView["match"]>;
  labels: Labels;
  lang: Lang;
}) {
  return (
    <span
      className="inline-flex shrink-0 items-center gap-2 rounded-md border border-line-strong px-2 py-0.5 text-caption font-semibold leading-relaxed text-ink-2"
      data-testid="web-match"
      data-level={match.level}
    >
      <span className="flex items-end gap-0.5" aria-hidden="true">
        {BAR_HEIGHTS.map((height, i) => (
          <span
            key={height}
            className={`w-1 rounded-sm ${height} ${i < BARS[match.level] ? "bg-ink-2" : "bg-line"}`}
          />
        ))}
      </span>
      <span>
        {labels.match}: {labels.matchLevels[match.level]} · {localDigits(match.percent, lang)}%
      </span>
    </span>
  );
}

function Page({
  page,
  labels,
  externalHint,
  lang,
}: {
  page: WebPageView;
  labels: Labels;
  externalHint: string;
  lang: Lang;
}) {
  const Kind = page.government ? Landmark : Globe;
  return (
    <li
      className="space-y-2 border-t border-line pt-4 first:border-t-0 first:pt-0"
      data-testid="web-page"
      data-kind={page.government ? "government" : "web"}
    >
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1.5">
        <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-caption">
          <span
            className={`inline-flex items-center gap-1.5 font-semibold ${
              page.government ? "text-ink" : "text-ink-2"
            }`}
          >
            <Kind className="h-4 w-4 shrink-0" />
            {page.government ? labels.government : labels.other}
          </span>
          <span className="text-ink-3 [overflow-wrap:anywhere]">{page.host}</span>
        </p>
        {page.match ? <Match match={page.match} labels={labels} lang={lang} /> : null}
      </div>
      <p className="font-semibold leading-snug">
        <a
          href={page.href}
          target="_blank"
          rel="noopener noreferrer nofollow"
          referrerPolicy="no-referrer"
          className="link inline-flex items-start gap-2 [overflow-wrap:anywhere]"
        >
          <span>{page.title}</span>
          <ExternalLink className="mt-1 h-4 w-4 shrink-0" />
          <span className="sr-only">{externalHint}</span>
        </a>
      </p>
      {page.extract ? (
        // A rule at the side, as for a quotation: these are the page's words
        // as the search returned them, not agrilok's.
        <p className="border-l-2 border-line-strong pl-3 text-small text-ink-2">
          <span className="sr-only">{labels.extract}: </span>
          {page.extract}
        </p>
      ) : null}
    </li>
  );
}

export function WebResults({
  result,
  labels,
  searchLabels,
  externalHint,
  lang,
  idPrefix = "web",
  heading = "h2",
}: {
  result: AskResponse;
  labels: Labels;
  searchLabels: Dictionary["officialSearch"];
  externalHint: string;
  lang: Lang;
  /** Unique on the page, so several answers can sit in one conversation. */
  idPrefix?: string;
  heading?: "h2" | "h3";
}) {
  const step = nextStepAfter(result);
  if (step.kind === "nothing") return null;
  const Heading = heading;

  if (step.kind === "pages") {
    const provider = step.provider
      ? step.provider.charAt(0).toUpperCase() + step.provider.slice(1)
      : null;
    const scored = step.pages.some((page) => page.match);
    const first = step.pages.slice(0, SHOWN_FIRST);
    const rest = step.pages.slice(SHOWN_FIRST);
    const list = (pages: WebPageView[]) => (
      <ul className="space-y-4">
        {pages.map((page) => (
          <Page
            key={page.href}
            page={page}
            labels={labels}
            externalHint={externalHint}
            lang={lang}
          />
        ))}
      </ul>
    );
    return (
      <section
        className="card space-y-4 p-4 sm:p-5"
        aria-labelledby={`${idPrefix}-pages-title`}
        data-testid="web-results"
      >
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
            <Tag tone="outline">
              <Globe className="h-3.5 w-3.5 shrink-0" />
              {labels.tag}
            </Tag>
            <Heading id={`${idPrefix}-pages-title`} className="text-lead">
              {labels.title}
            </Heading>
          </div>
          <p className="text-small text-ink-2">{labels.lead}</p>
          {scored ? <p className="text-caption text-ink-3">{labels.matchNote}</p> : null}
        </div>
        {list(first)}
        {rest.length ? (
          <details className="border-t border-line pt-3" data-testid="web-more">
            <summary className="link inline-flex min-h-11 cursor-pointer items-center text-small font-semibold">
              {fmt(labels.more, { count: rest.length }, lang)}
            </summary>
            <div className="pt-3">{list(rest)}</div>
          </details>
        ) : null}
        <p className="flex flex-wrap gap-x-3 gap-y-1 text-caption text-ink-3">
          {step.searchedOn ? (
            <span>{fmt(labels.searched, { date: formatDate(step.searchedOn, lang) }, lang)}</span>
          ) : null}
          {provider ? <span>{fmt(labels.provider, { provider }, lang)}</span> : null}
        </p>
      </section>
    );
  }

  if (step.kind === "stopped") {
    // Nothing was searched and nothing is offered: no pages, and no link that
    // would search for the question in the student's own browser.
    return (
      <section
        className="flex gap-3 rounded-xl border border-line-strong bg-sunken px-4 py-3.5"
        aria-labelledby={`${idPrefix}-stopped-title`}
        data-testid="web-stopped"
        data-reason={step.reason}
      >
        <Shield className="mt-0.5 h-5 w-5 shrink-0 text-ink-2" />
        <div className="min-w-0 space-y-1.5 text-small">
          <Heading id={`${idPrefix}-stopped-title`} className="leading-snug">
            {labels.stoppedTitle}
          </Heading>
          <p className="text-ink">{labels.stopped[step.reason]}</p>
          {step.reason === "self_harm" ? (
            <p className="font-semibold text-ink">{labels.selfHarmHelp}</p>
          ) : (
            <p className="text-ink-2">
              {labels.stoppedLead} {labels.stoppedRephrase}
            </p>
          )}
        </div>
      </section>
    );
  }

  const why =
    step.why === "paused" && step.resumesAt
      ? fmt(labels.pausedUntil, { date: formatDateTime(step.resumesAt, lang) }, lang)
      : step.why
        ? labels[step.why]
        : null;
  return (
    <div className="space-y-3">
      {why ? (
        <p className="text-small text-ink-2" data-testid="web-results-status">
          {why}
        </p>
      ) : null}
      <OfficialSearch
        question={result.question}
        labels={searchLabels}
        externalHint={externalHint}
        idPrefix={idPrefix}
        heading={heading}
      />
    </div>
  );
}
