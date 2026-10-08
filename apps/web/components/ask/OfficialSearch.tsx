import { ExternalLink, Landmark } from "@/components/Icons";
import type { Dictionary } from "@/lib/i18n";
import { officialSearchUrl } from "@/lib/official-search";

// Where to look when the library could not answer: a search of government
// sites, opened by the student. Shared by the Ask form (a client component)
// and a stored answer's page (a server component), so it holds no state and
// imports nothing server-only.
//
// It is a link, never a form: the content security policy allows forms to
// post to this site only, and a link also works with JavaScript switched off.
// The search engine is told nothing about the page the student came from.

export function OfficialSearch({
  question,
  labels,
  externalHint,
}: {
  question: string;
  labels: Dictionary["officialSearch"];
  externalHint: string;
}) {
  const href = officialSearchUrl(question);
  if (!href) return null;
  return (
    <section
      className="card flex gap-3 p-4 sm:p-5"
      aria-labelledby="official-search-title"
      data-testid="official-search"
    >
      <Landmark className="mt-0.5 h-5 w-5 shrink-0 text-action-ink" />
      <div className="min-w-0 flex-1 space-y-3">
        <div className="space-y-1">
          <h2 id="official-search-title" className="text-lead">
            {labels.title}
          </h2>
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
