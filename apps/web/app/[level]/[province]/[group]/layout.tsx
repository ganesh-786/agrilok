import Link from "next/link";
import { headers } from "next/headers";
import { Suspense } from "react";

import { ChevronRight } from "@/components/Icons";
import { Wordmark } from "@/components/Logo";
import { AskChat } from "@/components/ask/AskChat";
import { AskLauncher } from "@/components/ask/AskLauncher";
import { ReadyAnswers } from "@/components/ask/ReadyAnswers";
import { AdaptiveChrome } from "@/components/shell/AdaptiveChrome";
import { ConnectivityBanner } from "@/components/shell/ConnectivityBanner";
import { ExamBar } from "@/components/shell/ExamBar";
import { LanguageSwitch } from "@/components/shell/LanguageSwitch";
import { ShellToasts } from "@/components/shell/ShellToasts";
import { ProgressSync } from "@/components/study/ProgressSync";
import { ThemeToggle } from "@/components/shell/ThemeToggle";
import { BottomNav, TopTabs, type NavItem } from "@/components/shell/StudyNav";
import { SITE_URL } from "@/lib/config";
import { showDemoBanner } from "@/lib/demo-banner";
import { sameContext } from "@/lib/context";
import { DATA_MODE, topicsInOrder } from "@/lib/data";
import { fmt, localDigits, tr } from "@/lib/format";
import { slugFromLevel } from "@/lib/levels";
import { getProfile } from "@/lib/preferences";
import { contextLabel, loadStudyContext, type ContextParams } from "@/lib/study-context";

// Ask is a server action on every page under this layout, and waits up to 180
// seconds for a new answer (lib/api.ts). Said here so a host does not cut it
// off sooner.
export const maxDuration = 200;

// The study shell. From the top: the masthead with the four destinations, then
// the exam bar, in the exam's own colour and in words, so Level 4 and Level 7
// can never be confused. The bar is the only place the exam is named and the
// only place it is changed. On a phone the destinations are a bar at the
// bottom instead. Ask is not a destination: it is a button in the bottom right
// corner of every one of them, opening a panel over the page (ADR-0015).
// Passing messages (a change of exam, back online) are toasts that leave by
// themselves; only a state that is still true, such as being offline, takes
// room on the page.
export default async function StudyLayout({
  children,
  params,
}: {
  children: React.ReactNode;
  params: ContextParams;
}) {
  const { ctx, syllabus, base, lang, t } = await loadStudyContext(params);
  // A public address shows the demo band by itself (lib/demo-banner.ts).
  const demoBanner = showDemoBanner(process.env.AGRILOK_DEMO_BANNER, (await headers()).get("host"));
  const profile = await getProfile();
  const mine = profile && !sameContext(profile, ctx) ? profile : null;
  const nav: NavItem[] = [
    { key: "home", href: base, label: t.nav.home },
    { key: "syllabus", href: `${base}/syllabus`, label: t.nav.syllabus },
    { key: "practice", href: `${base}/practice`, label: t.nav.practice },
    { key: "updates", href: `${base}/updates`, label: t.nav.updates },
  ];
  // Named in the panel when a demo answer points at a topic.
  const topics = syllabus
    ? topicsInOrder(syllabus).map(({ topic }) => ({
        id: topic.id,
        label: `${localDigits(topic.code, lang)} ${tr(topic.title, lang)}`,
      }))
    : [];

  return (
    <div className="flex min-h-dvh flex-col" data-level={ctx.level}>
      <AdaptiveChrome />
      {syllabus ? (
        <ProgressSync levelSlug={slugFromLevel(ctx.level)} syllabusId={syllabus.id} />
      ) : null}
      <noscript>
        <style>{`.study-header, .study-exam { position: static; }`}</style>
      </noscript>
      <header className="study-header z-30 border-b border-line bg-canvas lg:sticky lg:top-0">
        <div className="wrap flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2">
          <Link
            href={base}
            className="flex min-h-11 shrink-0 items-center no-underline"
            aria-label={`agrilok, ${t.nav.home}`}
          >
            <Wordmark />
          </Link>
          <div className="study-header-tabs order-3 hidden w-full min-w-0 lg:order-none lg:block lg:w-auto">
            <TopTabs items={nav} base={base} label={t.nav.main} />
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <ThemeToggle t={t} />
            <LanguageSwitch t={t} lang={lang} />
          </div>
        </div>
      </header>

      <ExamBar ctx={ctx} t={t} lang={lang} mine={mine} />

      {DATA_MODE === "demo" && demoBanner ? (
        <div className="bg-warning-tint text-warning">
          <details className="reveal wrap" data-testid="demo-notice">
            <summary className="flex min-h-11 items-center justify-between gap-3 py-1.5 text-caption font-semibold">
              <span>{t.demo.compactBanner}</span>
              <ChevronRight className="disclosure-icon h-4 w-4 shrink-0" />
            </summary>
            <div className="space-y-2 border-t border-warning/25 pb-3 pt-2 text-caption">
              <p>
                {t.demo.banner} {t.demo.bannerReal}
              </p>
              <Link href="/prototype" className="link inline-flex min-h-11 items-center">
                {t.demo.tools}
              </Link>
            </div>
          </details>
        </div>
      ) : null}

      <ConnectivityBanner offline={t.offline.offlineBanner} />

      <main id="main" tabIndex={-1} className="flex-1 pb-12 outline-none lg:pb-16">
        {children}
      </main>

      <footer className="study-footer border-t border-line pb-[calc(6rem+env(safe-area-inset-bottom))] lg:pb-0">
        <div className="wrap flex flex-col gap-x-10 gap-y-2 py-6 text-caption text-ink-3 lg:flex-row lg:items-start lg:justify-between">
          <p className="max-w-prose">{t.footer.independent}</p>
          <p className="flex shrink-0 flex-wrap gap-x-5">
            {[
              ["/how-it-works", t.nav.how],
              ["/sources", t.nav.sources],
              ["/privacy", t.footer.privacy],
            ].map(([href, label]) => (
              <Link key={href} href={href!} className="link inline-flex min-h-11 items-center">
                {label}
              </Link>
            ))}
          </p>
        </div>
      </footer>

      <BottomNav items={nav} base={base} label={t.nav.main} />

      {/* An exam with a syllabus has the conversation as its Ask page, so the
          panel steps aside there. Without one, that page only explains what
          is missing and the panel stays. */}
      <AskLauncher
        href={`${base}/ask`}
        hideOn={syllabus ? `${base}/ask` : null}
        labels={{
          launcher: t.chat.launcher,
          open: t.chat.open,
          title: t.chat.title,
          subtitle: t.chat.subtitle,
          fullPage: t.chat.fullPage,
          close: t.common.close,
        }}
      >
        <AskChat
          key={base}
          variant="panel"
          ready={
            <Suspense fallback={null}>
              <ReadyAnswers
                ctx={ctx}
                labels={{
                  title: t.chat.readyTitle,
                  verified: t.reviewState.verified,
                  pending: t.reviewState.pending,
                }}
              />
            </Suspense>
          }
          ctx={ctx}
          base={base}
          lang={lang}
          topics={topics}
          siteUrl={SITE_URL}
          labels={{
            ask: t.ask,
            chat: t.chat,
            answer: t.answer,
            webResults: t.webResults,
            officialSearch: t.officialSearch,
            source: t.source,
            common: t.common,
            reviewState: t.reviewState,
            demo: t.demo,
          }}
        />
      </AskLauncher>

      <Suspense>
        <ShellToasts
          switched={fmt(t.context.switched, { context: contextLabel(ctx, t, lang) }, lang)}
          kept={t.context.switchedKept}
          switchedDetail={t.context.switchedDetail}
          backOnline={t.offline.backOnline}
          close={t.common.close}
        />
      </Suspense>
    </div>
  );
}
