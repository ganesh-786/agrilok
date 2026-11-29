"use client";

import { useState } from "react";

import { Cloud } from "@/components/Icons";
import { Panel, Skeleton } from "@/components/ui/Blocks";
import { Callout } from "@/components/ui/Callout";
import { KeepError, startKeeping, stopKeeping, useAccount } from "@/lib/client/sync";
import type { Dictionary } from "@/lib/i18n";

type Labels = Dictionary["practice"]["keep"];

/**
 * The student's choice to keep a copy of their progress with an anonymous
 * account (ADR-0017). Off until they turn it on. Where accounts are not set
 * up, nothing is shown: a control that cannot work would be untrue.
 */
export function KeepProgress({ labels }: { labels: Labels }) {
  const account = useAccount();
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  if (account && !account.available) return null;

  async function act(action: () => Promise<void>) {
    setBusy(true);
    setProblem(null);
    try {
      await action();
      setConfirming(false);
    } catch (error) {
      setProblem(error instanceof KeepError && error.status === 429 ? labels.busy : labels.failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel id="keep" level={2} icon={<Cloud className="h-5 w-5" />} title={labels.title}>
      {account === null ? (
        <Skeleton lines={2} />
      ) : account.signedIn ? (
        <>
          <p className="text-small text-ink-2" role="status">
            {labels.on}
          </p>
          <p className="mt-2 text-caption text-ink-3">{labels.onLimit}</p>
          <div className="mt-auto flex flex-wrap gap-2 pt-4">
            {confirming ? (
              <>
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  disabled={busy}
                  onClick={() => act(stopKeeping)}
                >
                  {labels.deleteConfirm}
                </button>
                <button
                  type="button"
                  className="btn btn-quiet btn-sm"
                  disabled={busy}
                  onClick={() => setConfirming(false)}
                >
                  {labels.keep}
                </button>
              </>
            ) : (
              <button
                type="button"
                className="btn btn-quiet btn-sm"
                onClick={() => setConfirming(true)}
              >
                {labels.delete}
              </button>
            )}
          </div>
          {confirming ? <p className="mt-2 text-caption text-ink-2">{labels.deleteNote}</p> : null}
        </>
      ) : (
        <>
          <p className="text-small text-ink-2">{labels.off}</p>
          <p className="mt-2 text-caption text-ink-3">{labels.offPrivacy}</p>
          <div className="mt-auto pt-4">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={busy}
              onClick={() => act(startKeeping)}
            >
              {labels.start}
            </button>
          </div>
        </>
      )}
      {problem ? (
        <Callout tone="warning" role="alert" className="mt-3">
          {problem}
        </Callout>
      ) : null}
    </Panel>
  );
}
