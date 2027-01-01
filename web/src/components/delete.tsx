"use client";

import { useId, useRef, useState } from "react";
import { z } from "zod";
import { api, message } from "@/lib/api";

/** Deleting cannot be undone, so it always asks once. */
export function Delete({
  path,
  what,
  detail,
  onDone,
}: {
  path: string;
  what: string;
  detail: string;
  onDone: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();

  async function confirm() {
    setBusy(true);
    setProblem(undefined);
    try {
      await api(path, z.null(), { method: "DELETE" });
      dialog.current?.close();
      onDone();
    } catch (error) {
      setProblem(message(error));
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className="min-h-11 px-1 text-left font-semibold break-words text-bad underline underline-offset-4"
        onClick={() => dialog.current?.showModal()}
      >
        Delete {what}
      </button>
      <dialog
        ref={dialog}
        aria-labelledby={title}
        className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-card border border-line bg-sheet p-6 text-ink"
      >
        <h2 id={title} className="text-title break-words">
          Delete {what}?
        </h2>
        <p className="mt-2 text-muted">{detail} This cannot be undone.</p>
        {problem && (
          <p role="alert" className="mt-3 rounded-control bg-bad-tint px-3 py-2 text-bad">
            {problem}
          </p>
        )}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <button
            type="button"
            autoFocus
            className="button button-quiet"
            disabled={busy}
            onClick={() => dialog.current?.close()}
          >
            Keep
          </button>
          <button type="button" className="button button-main" disabled={busy} onClick={confirm}>
            {busy ? "Deleting" : "Delete for good"}
          </button>
        </div>
      </dialog>
    </>
  );
}
