"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";

import { Chat, Close, Expand } from "@/components/Icons";

// Ask, from every study page: a button that floats in the bottom right corner
// and a panel that opens from it (ADR-0015). It replaced the fifth tab.
//
// On a phone the panel fills the screen and is a modal dialog: the page behind
// it cannot be reached until it is closed. From a tablet up it is a small
// window in the corner and is not modal, so a student can keep reading the
// topic they are asking about. Escape closes it either way, wherever the
// focus is, so it can never hold a focused control underneath it (WCAG 2.2,
// 2.4.11). Closing returns the focus to the button.
//
// Before script runs, and with it switched off, the button is an ordinary
// link to the Ask page, which holds the same conversation and a form that
// posts without script.
//
// The native <dialog> does the modal work (the page made inert, the focus
// kept inside, Escape) so none of it is rebuilt here.

function noop() {
  return () => {};
}

export type LauncherLabels = {
  launcher: string;
  open: string;
  title: string;
  subtitle: string;
  fullPage: string;
  close: string;
};

export function AskLauncher({
  href,
  hideOn,
  labels,
  children,
}: {
  /** The Ask page: where the button leads without script, and the "full page" link. */
  href: string;
  /** A path on which nothing is shown, because that page is the conversation. */
  hideOn: string | null;
  labels: LauncherLabels;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const launcherRef = useRef<HTMLButtonElement>(null);
  // Closing by the student puts the focus back on the button. Closing because
  // the page changed does not: the new page decides where the focus goes.
  const focusOnClose = useRef(true);
  const focusOwed = useRef(false);
  const [open, setOpen] = useState(false);
  // A button once script can open the panel; a link until then.
  const scripted = useSyncExternalStore(
    noop,
    () => true,
    () => false,
  );
  const titleId = useId();
  const panelId = useId();
  const away = hideOn !== null && pathname === hideOn;

  function openPanel() {
    const dialog = dialogRef.current;
    if (!dialog || dialog.open) return;
    // The same width the stylesheet changes the panel's shape at.
    if (window.matchMedia("(min-width: 40rem)").matches) dialog.show();
    else dialog.showModal();
    setOpen(true);
    // After the dialog has placed its own focus, move it to the question.
    requestAnimationFrame(() => dialog.querySelector<HTMLTextAreaElement>("textarea")?.focus());
  }

  // Escape closes the panel from anywhere while it is not modal. A modal
  // dialog is closed by the browser, and one opened on top of this panel
  // (a sheet) takes the key first.
  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      const dialog = dialogRef.current;
      if (!dialog?.open || dialog.matches(":modal")) return;
      if (document.querySelector("dialog:modal")) return;
      event.preventDefault();
      dialog.close();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  // The page changed under an open panel. A full-screen panel must not stay
  // in front of the page a link inside it just opened, and no panel is shown
  // on the Ask page, which is the conversation itself. The corner window on a
  // wide screen stays, so a student can ask about the page they opened.
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog?.open) return;
    if (away || dialog.matches(":modal")) {
      focusOnClose.current = false;
      dialog.close();
    }
  }, [pathname, away]);

  // The button is not drawn while the panel is open, so the focus can only
  // go back to it once it is there again.
  useEffect(() => {
    if (open || !focusOwed.current) return;
    focusOwed.current = false;
    launcherRef.current?.focus();
  }, [open]);

  const face = (
    <>
      <Chat className="h-6 w-6 shrink-0" />
      <span className="ask-launcher-label">{labels.launcher}</span>
    </>
  );

  return (
    <>
      {scripted ? (
        <button
          ref={launcherRef}
          type="button"
          className="ask-launcher"
          hidden={open || away}
          aria-label={labels.open}
          aria-haspopup="dialog"
          aria-expanded={open}
          aria-controls={panelId}
          data-testid="ask-launcher"
          onClick={openPanel}
        >
          {face}
        </button>
      ) : (
        <a
          href={href}
          className="ask-launcher"
          hidden={away}
          aria-label={labels.open}
          data-testid="ask-launcher"
        >
          {face}
        </a>
      )}
      <dialog
        ref={dialogRef}
        id={panelId}
        className="ask-panel"
        aria-labelledby={titleId}
        data-testid="ask-panel"
        onClose={() => {
          // Every way of closing ends here: the close button, Escape on
          // either kind of panel, and a change of page.
          focusOwed.current = focusOnClose.current;
          focusOnClose.current = true;
          setOpen(false);
        }}
      >
        <header className="ask-panel-head">
          <Chat className="h-6 w-6 shrink-0" />
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="text-lead leading-snug">
              {labels.title}
            </h2>
            <p className="text-caption text-on-hero-2">{labels.subtitle}</p>
          </div>
          <Link
            href={href}
            className="ask-panel-action"
            aria-label={labels.fullPage}
            title={labels.fullPage}
            data-testid="ask-full-page"
          >
            <Expand className="h-5 w-5" />
          </Link>
          <button
            type="button"
            className="ask-panel-action"
            aria-label={labels.close}
            title={labels.close}
            data-testid="ask-close"
            onClick={() => dialogRef.current?.close()}
          >
            <Close className="h-5 w-5" />
          </button>
        </header>
        {/* On the Ask page the conversation is the page; a second copy is not kept here. */}
        {away ? null : children}
      </dialog>
    </>
  );
}
