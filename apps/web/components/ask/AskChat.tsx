"use client";

import Link from "next/link";
import { useActionState, useEffect, useId, useRef, useState } from "react";

import { askAction, type AskState, type AskTurn } from "@/app/actions";
import { AnswerView } from "@/components/AnswerView";
import { ArrowRight, Book, Globe, Send, Shield } from "@/components/Icons";
import { Callout } from "@/components/ui/Callout";
import { SourceCitation } from "@/components/ui/SourceCitation";
import { DemoTag, ReviewLabel, Tag } from "@/components/ui/Tag";
import { useOnline } from "@/lib/client/connectivity";
import {
  appendTurn,
  clearConversation,
  useConversation,
  type Turn,
} from "@/lib/client/conversation";
import type { ExamContext } from "@/lib/contracts";
import { isAskKey } from "@/lib/enter-to-ask";
import { fmt, formatDate, tr } from "@/lib/format";
import type { Dictionary, Lang } from "@/lib/i18n";
import { slugFromLevel } from "@/lib/levels";

// The Ask conversation: a question box, and above it what was asked and what
// came back. It is drawn twice, by the floating panel on every study page and
// by the Ask page itself, and both show the same conversation.
//
// A reply is one of three things, and each says which it is:
//
//   from the library   an answer with numbered citations to official documents
//                      and its review state (ADR-0003)
//   web search         pages to read, each marked as a government site or
//                      another website and with how closely it matches. Not an
//                      answer, and nobody here has checked them (ADR-0015)
//   not searched       the web is never searched for this kind of request
//
// Nothing here writes an answer. The reply is whatever the server sent.
//
// The form is a real form with a server action, so on the Ask page a question
// can be asked with JavaScript switched off: the page comes back with the
// reply in it. The conversation before it is kept by script only.

export type ChatLabels = Pick<
  Dictionary,
  | "ask"
  | "chat"
  | "answer"
  | "webResults"
  | "officialSearch"
  | "source"
  | "common"
  | "reviewState"
  | "demo"
>;

type TopicOption = { id: string; label: string };

const IDLE: AskState = { status: "idle" };

function DemoReply({
  result,
  base,
  lang,
  labels,
  topics,
}: {
  result: Extract<AskTurn, { via: "demo" }>["result"];
  base: string;
  lang: Lang;
  labels: ChatLabels;
  topics: TopicOption[];
}) {
  const a = labels.ask;
  // Said on every reply that did not come from the real service, so a demo
  // answer is never taken for one.
  const mode = <p className="text-caption text-ink-3">{labels.chat.demoMode}</p>;
  if (result.status === "answered") {
    return (
      <div className="space-y-4" data-testid="demo-answer">
        <div className="flex flex-wrap items-center gap-2">
          {result.provenance === "demo" ? <DemoTag t={labels} /> : null}
          <ReviewLabel state={result.review} t={labels} />
        </div>
        <div className="space-y-3 text-ink">
          <p>{tr(result.answer, lang)}</p>
          {result.points.length ? (
            <ul className="list-disc space-y-1.5 pl-5">
              {result.points.map((point) => (
                <li key={tr(point, lang)}>{tr(point, lang)}</li>
              ))}
            </ul>
          ) : null}
        </div>
        <p className="text-caption text-ink-3">
          {result.provenance === "demo" ? a.demoAnswer : a.fromSyllabus}
        </p>
        <section className="space-y-3 border-t border-line pt-4">
          <h3 className="text-lead">{a.sources}</h3>
          <ol className="space-y-3">
            {result.citations.map((citation, index) => (
              <li key={index} className="border-t border-line pt-4 first:border-t-0 first:pt-0">
                <SourceCitation citation={citation} n={index + 1} lang={lang} labels={labels} />
              </li>
            ))}
          </ol>
        </section>
        {result.relatedTopicIds.length ? (
          <section className="space-y-2">
            <h3 className="text-lead">{a.related}</h3>
            <div className="flex flex-wrap gap-2">
              {result.relatedTopicIds.map((topicId) => (
                <Link
                  key={topicId}
                  href={`${base}/syllabus/${encodeURIComponent(topicId)}`}
                  className="btn btn-secondary btn-sm"
                >
                  {topics.find((topic) => topic.id === topicId)?.label ?? topicId}
                  <ArrowRight className="h-4 w-4 shrink-0" />
                </Link>
              ))}
            </div>
          </section>
        ) : null}
        {mode}
      </div>
    );
  }
  if (result.status === "unsupported") {
    return (
      <div className="space-y-3" data-testid="demo-unsupported">
        <Callout tone="info" title={a.unsupportedTitle}>
          <p>{a.unsupportedBody}</p>
          <p className="mt-2">
            <Link href={`${base}/syllabus`} className="link font-semibold">
              {a.searchInstead}
            </Link>
          </p>
        </Callout>
        {mode}
      </div>
    );
  }
  return (
    <div className="space-y-3" data-testid="demo-paused">
      <Callout tone="warning" title={a.unavailableTitle}>
        {fmt(
          a.unavailableBody,
          { date: result.resumesAt ? formatDate(result.resumesAt, lang) : "" },
          lang,
        )}
      </Callout>
    </div>
  );
}

function Reply({
  turn,
  prefix,
  base,
  lang,
  labels,
  topics,
  siteUrl,
}: {
  turn: AskTurn;
  prefix: string;
  base: string;
  lang: Lang;
  labels: ChatLabels;
  topics: TopicOption[];
  siteUrl: string;
}) {
  if (turn.via === "demo") {
    return (
      <DemoReply result={turn.result} base={base} lang={lang} labels={labels} topics={topics} />
    );
  }
  return (
    <div className="space-y-3">
      {turn.result.status === "answered" ? (
        <Tag tone="neutral">
          <Book className="h-3.5 w-3.5 shrink-0" />
          {labels.chat.fromLibrary}
        </Tag>
      ) : null}
      <AnswerView
        result={turn.result}
        labels={labels.answer}
        sourceLabels={labels}
        searchLabels={labels.officialSearch}
        webLabels={labels.webResults}
        lang={lang}
        siteUrl={siteUrl}
        prefix={prefix}
        embedded
      />
    </div>
  );
}

function Intro({ labels, disclose }: { labels: ChatLabels; disclose: boolean }) {
  const c = labels.chat;
  const points = [
    { Icon: Book, text: c.emptyLibrary },
    { Icon: Globe, text: c.emptyWeb },
    { Icon: Shield, text: c.emptyGuard },
  ];
  return (
    <div className="space-y-3" data-testid="ask-intro">
      <p className="font-display text-lead">{c.emptyTitle}</p>
      <ul className="space-y-2.5">
        {points.map(({ Icon, text }) => (
          <li key={text} className="flex gap-3 text-small text-ink-2">
            <Icon className="mt-1 h-4 w-4 shrink-0 text-action-ink" />
            <span>{text}</span>
          </li>
        ))}
      </ul>
      {/* Where a question goes, said before the first one is sent. The Ask
          page says it under its question box instead, where it always shows. */}
      {disclose ? <p className="text-caption text-ink-3">{c.sendsTo}</p> : null}
    </div>
  );
}

export function AskChat({
  ctx,
  base,
  lang,
  labels,
  topics,
  siteUrl,
  variant,
  ready,
}: {
  ctx: ExamContext;
  base: string;
  lang: Lang;
  labels: ChatLabels;
  topics: TopicOption[];
  siteUrl: string;
  /** "panel" fills the floating panel and scrolls inside it. "page" is the Ask page. */
  variant: "panel" | "page";
  /** Questions answered ahead of time (ReadyAnswers), offered before the first question. */
  ready?: React.ReactNode;
}) {
  const [state, action, pending] = useActionState<AskState, FormData>(askAction, IDLE);
  const history = useConversation(base);
  // The question on its way, shown at once so the student sees it was sent.
  const [sent, setSent] = useState("");
  // The last reply stays in the form's own state after "Clear", so it is
  // marked as dismissed there instead of being drawn again.
  const [dismissed, setDismissed] = useState<string | null>(null);
  const uid = useId();
  const online = useOnline();
  const fieldRef = useRef<HTMLTextAreaElement>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const lastRef = useRef<HTMLLIElement>(null);
  const pendingRef = useRef<HTMLDivElement>(null);
  const a = labels.ask;
  const c = labels.chat;
  const panel = variant === "panel";
  const draftKey = `agrilok:ask-draft:${base}`;
  const problem = state.status === "problem" ? state : null;

  // The reply the form just received is drawn straight from the form's state,
  // so it is there before any script runs. Script then files it with the rest.
  const arrived: Turn | null =
    state.status === "done" && state.id !== dismissed ? { id: state.id, turn: state.turn } : null;
  const turns =
    arrived && !history.some((turn) => turn.id === arrived.id) ? [...history, arrived] : history;

  useEffect(() => {
    if (state.status === "done") appendTurn(base, { id: state.id, turn: state.turn });
  }, [state, base]);

  useEffect(() => {
    const field = fieldRef.current;
    if (!field || field.value) return;
    try {
      // Uncontrolled so the server-rendered form also works without JavaScript.
      field.value = window.sessionStorage.getItem(draftKey)?.slice(0, 1000) ?? "";
    } catch {
      // With storage blocked the current question remains in the field.
    }
  }, [draftKey]);

  function keepDraft(question: string) {
    try {
      if (question) window.sessionStorage.setItem(draftKey, question);
      else window.sessionStorage.removeItem(draftKey);
    } catch {
      // Asking must still work when storage is unavailable.
    }
  }

  // Bring what just changed into view. Inside the panel only the panel's own
  // list is moved, never the page behind it.
  function reveal(element: HTMLElement | null, edge: "start" | "end") {
    if (!element) return;
    const log = logRef.current;
    if (panel && log) {
      const top = element.getBoundingClientRect().top - log.getBoundingClientRect().top;
      const target =
        edge === "start" ? log.scrollTop + top - 12 : log.scrollHeight - log.clientHeight;
      log.scrollTop = Math.max(0, target);
    } else {
      element.scrollIntoView({ block: edge === "start" ? "start" : "nearest" });
    }
  }

  useEffect(() => {
    if (!pending) return;
    // The question has been taken by the form by now, so the box can be
    // emptied for the next one. If it comes back with something to fix, the
    // form puts it back.
    if (fieldRef.current) fieldRef.current.value = "";
    reveal(pendingRef.current, "end");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when sending starts
  }, [pending]);

  useEffect(() => {
    if (state.status === "idle") return;
    if (state.status === "problem") {
      // Something to fix: back to the question, which the form has restored.
      fieldRef.current?.focus();
      return;
    }
    keepDraft("");
    reveal(lastRef.current, "start");
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs when a reply arrives
  }, [state]);

  const problemText = problem
    ? problem.problem === "rate_limited"
      ? c.rateLimited
      : problem.problem === "unreadable"
        ? c.unreadable
        : problem.problem === "no_service"
          ? c.noService
          : problem.problem === "try_later"
            ? c.tryLater
            : a.invalid[problem.problem]
    : null;

  const fieldId = `${uid}-question`;
  const hintId = `${uid}-hint`;
  const errorId = `${uid}-error`;
  const showIntro = !turns.length && !pending;

  return (
    <div
      className={panel ? "flex min-h-0 flex-1 flex-col" : "min-w-0 space-y-6"}
      data-testid="ask-chat"
      data-variant={variant}
    >
      <div
        ref={logRef}
        className={
          panel
            ? // relative: screen-reader-only labels inside the replies are
              // absolutely positioned, and without a positioned ancestor here
              // they belonged to the panel, escaped this scroller's clipping
              // and made the panel itself scroll the header out of view.
              "relative min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-4 py-4"
            : "space-y-6"
        }
        data-testid="ask-log-scroller"
      >
        {showIntro ? (
          <div className={panel ? "" : "card p-5 sm:p-6"}>
            <Intro labels={labels} disclose={panel} />
            {ready ? <div className="mt-5">{ready}</div> : null}
          </div>
        ) : null}

        <div role="log" aria-label={c.log} aria-relevant="additions" data-testid="ask-log">
          <ol className={panel ? "space-y-6" : "space-y-8"}>
            {turns.map((entry, index) => (
              <li
                key={entry.id}
                ref={index === turns.length - 1 ? lastRef : undefined}
                className="space-y-3"
                data-testid="ask-turn"
              >
                <div className="flex justify-end">
                  <p className="ask-bubble" data-testid="ask-question">
                    <span className="sr-only">{a.you}: </span>
                    {entry.turn.result.question}
                  </p>
                </div>
                <div className="feedback-enter" data-testid="ask-reply">
                  <span className="sr-only">{c.reply}: </span>
                  <Reply
                    turn={entry.turn}
                    prefix={`${uid}t${index}`}
                    base={base}
                    lang={lang}
                    labels={labels}
                    topics={topics}
                    siteUrl={siteUrl}
                  />
                </div>
              </li>
            ))}
          </ol>
        </div>

        {pending ? (
          <div ref={pendingRef} className="space-y-3" data-testid="ask-pending">
            {sent ? (
              <div className="flex justify-end">
                <p className="ask-bubble">
                  <span className="sr-only">{a.you}: </span>
                  {sent}
                </p>
              </div>
            ) : null}
            <p className="flex items-center gap-2.5 text-small text-ink-2" role="status">
              <span className="ask-dots" aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
              {c.thinking}
            </p>
          </div>
        ) : null}

        {turns.length ? (
          <p className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-caption text-ink-3">
            <span>{c.kept}</span>
            <button
              type="button"
              className="link min-h-11 font-semibold"
              onClick={() => {
                if (state.status === "done") setDismissed(state.id);
                clearConversation(base);
                fieldRef.current?.focus();
              }}
            >
              {c.clear}
            </button>
          </p>
        ) : null}
      </div>

      <form
        id={panel ? undefined : "written-question"}
        tabIndex={panel ? undefined : -1}
        action={action}
        className={
          panel
            ? "shrink-0 space-y-2 border-t border-line bg-surface px-4 pb-[calc(0.875rem+env(safe-area-inset-bottom))] pt-3"
            : "card space-y-4 p-5 sm:p-6"
        }
        aria-busy={pending}
        onSubmit={(event) => {
          const question = fieldRef.current?.value ?? "";
          keepDraft(question);
          // Offline, the question is kept in the box and sent by the student
          // once they are back, not lost to a failed request.
          if (online === false) {
            event.preventDefault();
            return;
          }
          setSent(question.trim());
        }}
      >
        <input type="hidden" name="level" value={slugFromLevel(ctx.level)} />
        <input type="hidden" name="province" value={ctx.province} />
        <input type="hidden" name="group" value={ctx.group} />
        <div>
          <label
            id={panel ? undefined : "ask-form-title"}
            htmlFor={fieldId}
            className={panel ? "sr-only" : "block text-title font-semibold"}
          >
            {a.label}
          </label>
          {panel ? null : <p className="mt-2 text-small text-ink-2">{a.privacy}</p>}
        </div>
        <div className={panel ? "flex items-end gap-2" : "space-y-4"}>
          <textarea
            ref={fieldRef}
            id={fieldId}
            name="question"
            rows={panel ? 2 : 5}
            maxLength={1000}
            required
            defaultValue={problem ? problem.question : ""}
            placeholder={a.placeholder}
            className={
              panel
                ? "field max-h-40 min-h-[3.25rem] flex-1 resize-none"
                : "field min-h-36 resize-y"
            }
            aria-describedby={`${hintId}${problem ? ` ${errorId}` : ""}`}
            aria-invalid={problem ? true : undefined}
            onChange={(event) => keepDraft(event.currentTarget.value)}
            onKeyDown={(event) => {
              // On a touch screen Enter must stay a new line: a phone keyboard
              // has no Shift + Enter, and a half-written question sent by
              // accident spends a live answer (lib/enter-to-ask.ts).
              const touchScreen = window.matchMedia("(pointer: coarse)").matches;
              const key = {
                key: event.key,
                shiftKey: event.shiftKey,
                altKey: event.altKey,
                ctrlKey: event.ctrlKey,
                metaKey: event.metaKey,
                isComposing: event.nativeEvent.isComposing,
                keyCode: event.keyCode,
              };
              if (isAskKey(key, touchScreen) && !pending) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
          />
          {panel ? (
            <button
              type="submit"
              className="btn btn-primary h-[3.25rem] w-[3.25rem] shrink-0 px-0"
              disabled={pending}
              aria-label={pending ? a.submitting : a.submit}
            >
              <Send className="h-5 w-5" />
            </button>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p id={hintId} className="text-caption text-ink-3">
                <span className="pointer-coarse:hidden">{a.enterHint}</span>
                <span className="hidden pointer-coarse:inline">{a.enterHintTouch}</span>
              </p>
              <button type="submit" className="btn btn-primary w-full sm:w-auto" disabled={pending}>
                <Send className="h-5 w-5" />
                {pending ? a.submitting : a.submit}
              </button>
            </div>
          )}
        </div>
        {problemText ? (
          <p
            id={errorId}
            role="alert"
            className="text-small font-semibold text-danger"
            data-testid="ask-error"
          >
            {problemText}
          </p>
        ) : null}
        {online === false ? (
          <Callout tone="offline" role="status" title={a.offlineTitle}>
            {a.offlineBody}
          </Callout>
        ) : null}
        {panel ? (
          // The panel is short on a phone, so where a question goes is said
          // once, in the introduction above, and this line stays one line.
          <p id={hintId} className="text-caption text-ink-3">
            {a.privacy}
          </p>
        ) : (
          <p className="text-caption text-ink-3">{c.sendsTo}</p>
        )}
      </form>
    </div>
  );
}
