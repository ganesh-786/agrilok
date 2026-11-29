import { ExternalLink, Landmark } from "@/components/Icons";
import type { Dictionary } from "@/lib/i18n";
import { officialSearchUrl } from "@/lib/official-search";

// Where to look when there are no web pages to show in the app: a search of
// government sites, opened by the student. Shared by the conversation (a
// client component) and a stored answer's page (a server component), so it
// holds no state and imports nothing server-only.
//
// It is a link, never a form: the content security policy allows forms to
// post to this site only, and a link also works with JavaScript switched off.
// The search engine is told nothing about the page the student came from.
//
// It is never rendered for a question the API's guard stopped: the caller
// (components/ask/WebResults.tsx) shows a statement and no link.

export function OfficialSearch({
  question,
  labels,
  externalHint,
  idPrefix = "official",
  heading = "h2",
}: {
  question: string;
  labels: Dictionary["officialSearch"];
  externalHint: string;
  /** Unique on the page, so several answers can sit in one conversation. */
  idPrefix?: string;
  heading?: "h2" | "h3";
}) {
  const href = officialSearchUrl(question);
  if (!href) return null;
  const Heading = heading;
  return (
    <section
      className="card flex gap-3 p-4 sm:p-5"
      aria-labelledby={`${idPrefix}-search-title`}
      data-testid="official-search"
    >
      <Landmark className="mt-0.5 h-5 w-5 shrink-0 text-action-ink" />
      <div className="min-w-0 flex-1 space-y-3">
        <div className="space-y-1">
          <Heading id={`${idPrefix}-search-title`} className="text-lead">
            {labels.title}
          </Heading>
          <p className="text-small text-ink-2">{labels.body}</p>
        </div>
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          referrerPolicy="no-referrer"
          className="btn btn-secondary flex w-full sm:inline-flex sm:w-auto"
        >
          {labels.action}
          <ExternalLink className="h-4 w-4 shrink-0" />
          <span className="sr-only">{externalHint}</span>
        </a>
        <p className="text-caption text-ink-3">{labels.note}</p>
      </div>
    </section>
  );
}
