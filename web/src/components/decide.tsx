"use client";

import { useRef, useState } from "react";
import { api, Approval, message } from "@/lib/api";
import { DECISION } from "@/lib/words";

const ACTIONS = [
  { status: "shortlisted", label: "Shortlist" },
  { status: "on_hold", label: "Put on hold" },
  { status: "rejected", label: "Reject" },
  { status: "undecided", label: "Back to undecided" },
];

/** Two steps: ask, then confirm. The server changes nothing until the second one. */
export function Decide({
  candidateId,
  number,
  current,
  onDone,
}: {
  candidateId: string;
  number: number;
  current: string;
  onDone: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [asked, setAsked] = useState<Approval>();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ bad: boolean; text: string }>();

  async function ask(status: string) {
    setBusy(true);
    setNote(undefined);
    try {
      const approval = await api(`/candidates/${candidateId}/decision`, Approval, {
        method: "POST",
        body: JSON.stringify({ status }),
        headers: { "Idempotency-Key": crypto.randomUUID() },
      });
      setAsked(approval);
      dialog.current?.showModal();
    } catch (error) {
      setNote({ bad: true, text: message(error) });
    } finally {
      setBusy(false);
    }
  }

  async function answer(approve: boolean) {
    if (!asked || busy) return;
    setBusy(true);
    try {
      const result = await api(`/approvals/${asked.id}`, Approval, {
        method: "POST",
        body: JSON.stringify({ approve }),
      });
      setNote(
        {
          done: { bad: false, text: `Saved: ${DECISION[result.new_status]}.` },
          cancelled: { bad: false, text: "Nothing was changed." },
          expired: {
            bad: true,
            text: "That took too long, so nothing was changed. Ask again.",
          },
          stopped: { bad: true, text: result.reason ?? "Nothing was changed." },
          pending: {
            bad: true,
            text: "Still waiting for an answer. Try again.",
          },
        }[result.state],
      );
      onDone();
    } catch (error) {
      setNote({
        bad: true,
        text: `${message(error)} Reload to see whether it was saved.`,
      });
    } finally {
      dialog.current?.close();
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="decision" className="card grid gap-3 p-5">
      <h2 id="decision" className="text-title">
        Your decision
      </h2>
      <p className="text-muted">
        Now: <strong className="text-ink">{DECISION[current]}</strong>
      </p>
      <div className="flex flex-wrap gap-2">
        {ACTIONS.filter((a) => a.status !== current).map((a) => (
          <button
            key={a.status}
            type="button"
            className="button button-quiet"
            disabled={busy}
            onClick={() => ask(a.status)}
          >
            {a.label}
          </button>
        ))}
      </div>
      <p role="status" className={note?.bad ? "text-bad" : "text-muted"}>
        {note?.text}
      </p>

      <dialog
        ref={dialog}
        aria-labelledby="confirm-title"
        onCancel={(event) => {
          event.preventDefault(); // Escape means no, and the server has to hear it
          void answer(false);
        }}
        className="m-auto w-[min(28rem,calc(100vw-2rem))] rounded-card border border-line bg-sheet p-6 text-ink"
      >
        {asked && (
          <>
            <h2 id="confirm-title" className="text-title">
              Change resume {number} to {DECISION[asked.new_status].toLowerCase()}?
            </h2>
            <p className="mt-2 text-muted">
              It is {DECISION[asked.old_status].toLowerCase()} now.{" "}
              {asked.new_status === "rejected"
                ? "The software rejects nobody. Confirm only if you have read the resume yourself."
                : "You can change it again later. Every change is logged with your account."}
            </p>
            <div className="mt-6 flex flex-wrap justify-end gap-2">
              <button
                type="button"
                autoFocus
                className="button button-quiet"
                disabled={busy}
                onClick={() => answer(false)}
              >
                Cancel
              </button>
              <button
                type="button"
                className="button button-main"
                disabled={busy}
                onClick={() => answer(true)}
              >
                Yes, {ACTIONS.find((a) => a.status === asked.new_status)?.label.toLowerCase()}
              </button>
            </div>
          </>
        )}
      </dialog>
    </section>
  );
}
