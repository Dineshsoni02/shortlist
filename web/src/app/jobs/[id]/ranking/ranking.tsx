"use client";

import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { z } from "zod";
import { JobHeader, Problem } from "@/components/job-tabs";
import { Trust } from "@/components/trust";
import { api, message, Ranked, Requirements, type Requirement } from "@/lib/api";
import { DECISION, years } from "@/lib/words";

const Rows = z.array(Ranked);
const COMPARE = 3;

export function Ranking({ jobId }: { jobId: string }) {
  const [rows, setRows] = useState<Ranked[]>();
  const [asks, setAsks] = useState<Requirement[]>([]);
  const [problem, setProblem] = useState<string>();
  const [picked, setPicked] = useState<string[]>([]);
  const waiting = rows?.some((r) => r.state === "waiting") ?? false;

  // Scores arrive in the background, so look again while some are missing.
  useEffect(() => {
    let current = true;
    const load = () =>
      Promise.all([
        api(`/jobs/${jobId}/ranking`, Rows),
        api(`/jobs/${jobId}/requirements`, Requirements),
      ]).then(
        ([found, list]) => {
          if (!current) return;
          setRows(found);
          setAsks(list.items);
          setProblem(undefined);
        },
        (error: unknown) => current && setProblem(message(error)),
      );
    void load();
    const timer = waiting ? setInterval(load, 2000) : undefined;
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [jobId, waiting]);

  const of = (state: Ranked["state"]) => rows?.filter((r) => r.state === state) ?? [];
  const ranked = of("ranked");
  const unchecked = of("needs_check");
  const failed = of("failed");
  const scoring = asks.length > 0 ? of("waiting").length : 0;
  const one = unchecked.length === 1;

  return (
    <>
      <JobHeader jobId={jobId} />
      {problem && !rows && <Problem title="The ranking could not load" text={problem} />}
      {!rows && !problem && <div className="working mt-8 h-40 rounded-card bg-tint" />}
      {rows && (
        <div className="mt-8 grid gap-5">
          <Trust />
          {problem && (
            <p role="alert" className="rounded-control bg-bad-tint px-3 py-2 text-bad">
              {problem}
            </p>
          )}
          {rows.length === 0 ? (
            <Next href={`/jobs/${jobId}`} action="Add resumes">
              There are no resumes for this job yet.
            </Next>
          ) : (
            asks.length === 0 && (
              <Next href={`/jobs/${jobId}/requirements`} action="Write the requirements">
                Resumes are compared with what the job asks for. That list is still empty.
              </Next>
            )
          )}
          {unchecked.length > 0 && (
            <Next
              href={`/candidates/${unchecked[0].candidate_id}`}
              action={`Check resume ${unchecked[0].number}`}
            >
              {one ? "1 resume has" : `${unchecked.length} resumes have`} not been checked by a
              person, so {one ? "it is" : "they are"} not in the order.
            </Next>
          )}
          {ranked.length > 0 && (
            <Weights
              jobId={jobId}
              asks={asks}
              onSaved={(items, fresh) => {
                setAsks(items);
                setRows(fresh);
              }}
            />
          )}
          <p role="status" className="text-sm text-muted tabular-nums">
            {scoring > 0
              ? `Scoring. ${ranked.length} of ${ranked.length + scoring} done.`
              : ranked.length > 0 && `${ranked.length} in order`}
          </p>

          {ranked.length > 0 && (
            <ol className="grid gap-2" aria-label="Resumes in order">
              {ranked.map((row) => (
                <Row
                  key={row.candidate_id}
                  row={row}
                  picked={picked.includes(row.candidate_id)}
                  full={picked.length >= COMPARE}
                  onPick={(on) =>
                    setPicked((old) =>
                      on ? [...old, row.candidate_id] : old.filter((id) => id !== row.candidate_id),
                    )
                  }
                />
              ))}
            </ol>
          )}

          {failed.length > 0 && (
            <section aria-labelledby="failed">
              <h2 id="failed" className="text-title">
                Could not be scored
              </h2>
              <ul className="mt-2 grid gap-1">
                {failed.map((r) => (
                  <li key={r.candidate_id}>
                    <Link
                      href={`/candidates/${r.candidate_id}`}
                      className="inline-block py-2 underline underline-offset-4"
                    >
                      Resume {r.number}: confirm its text again to retry
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {picked.length > 0 && (
            <div className="sticky bottom-3 flex flex-wrap items-center justify-between gap-3 rounded-card border border-control bg-sheet p-3 shadow-card">
              <p className="px-1 text-sm">
                {picked.length === 1
                  ? "Choose one or two more to compare."
                  : `${picked.length} chosen`}
              </p>
              {picked.length > 1 && (
                <Link
                  href={`/jobs/${jobId}/compare?ids=${picked.join(",")}`}
                  className="button button-main"
                >
                  Compare side by side
                </Link>
              )}
            </div>
          )}
        </div>
      )}
    </>
  );
}

function Next({
  href,
  action,
  children,
}: {
  href: string;
  action: string;
  children: React.ReactNode;
}) {
  return (
    <div className="card flex flex-wrap items-center justify-between gap-4 p-5">
      <p className="min-w-0 flex-1 basis-56">{children}</p>
      <Link href={href} className="button button-main">
        {action}
      </Link>
    </div>
  );
}

const TONE: Record<string, string> = {
  shortlisted: "bg-tint text-good",
  on_hold: "bg-warn-tint text-warn",
  rejected: "bg-bad-tint text-bad",
};

function Row({
  row,
  picked,
  full,
  onPick,
}: {
  row: Ranked;
  picked: boolean;
  full: boolean;
  onPick: (on: boolean) => void;
}) {
  const still = useReducedMotion();
  const likely = row.findings.filter((f) => f.verified).length;
  const musts = row.findings.filter((f) => f.must && !f.verified).length;
  const body = (
    <div className="grid grid-cols-[2.25rem_1fr] gap-x-3">
      <span className="text-title text-muted tabular-nums">
        <span className="sr-only">Place </span>
        {row.rank}
      </span>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <h2 className="text-title">
            <Link
              href={`/candidates/${row.candidate_id}/evidence`}
              className="underline decoration-line underline-offset-4 hover:decoration-current"
            >
              Resume {row.number}
            </Link>
          </h2>
          {row.decision !== "undecided" && (
            <span
              className={`rounded-full px-2.5 py-1 text-sm font-semibold ${TONE[row.decision]}`}
            >
              {DECISION[row.decision]}
            </span>
          )}
        </div>
        <ul className="mt-2 flex gap-1" aria-hidden="true">
          {row.findings.map((f) => (
            <li
              key={f.requirement_id}
              title={f.requirement}
              className={`h-2 max-w-10 flex-1 rounded-full border ${
                f.verified ? "border-brand bg-brand" : "border-control"
              }`}
            />
          ))}
        </ul>
        <p className="mt-2 text-sm text-muted">
          Likely text for {likely} of {row.findings.length} requirements
          {musts > 0 && `, ${musts} ${musts === 1 ? "must-have" : "must-haves"} not verified`}. In
          dated jobs: {years(row.experience_months, row.experience_approximate)}.
        </p>
        {row.gives_orders && (
          <p className="mt-2 rounded-control bg-warn-tint px-3 py-2 text-sm text-warn">
            Contains text aimed at the software. That sentence was left out of the scoring.
          </p>
        )}
        <label className="mt-1 flex min-h-11 w-fit items-center gap-2.5 text-sm">
          <input
            type="checkbox"
            className="size-5 accent-brand"
            checked={picked}
            disabled={!picked && full}
            aria-label={`Compare resume ${row.number}`}
            onChange={(e) => onPick(e.target.checked)}
          />
          Compare
        </label>
      </div>
    </div>
  );
  const look = "card px-4 pt-4 pb-2";
  if (still) return <li className={look}>{body}</li>;
  return (
    <motion.li
      layout="position"
      transition={{ type: "spring", duration: 0.3, bounce: 0.1 }}
      className={look}
    >
      {body}
    </motion.li>
  );
}

/** A changed weight is saved at once. It only changes the arithmetic, so the order follows soon. */
function Weights({
  jobId,
  asks,
  onSaved,
}: {
  jobId: string;
  asks: Requirement[];
  onSaved: (items: Requirement[], rows: Ranked[]) => void;
}) {
  const [draft, setDraft] = useState<Record<string, number>>({});
  const [note, setNote] = useState("");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const latest = useRef(0);

  function change(id: string, weight: number) {
    const next = { ...draft, [id]: weight };
    const mine = ++latest.current;
    setDraft(next);
    setNote("");
    clearTimeout(timer.current);
    timer.current = setTimeout(async () => {
      try {
        const saved = await api(`/jobs/${jobId}/requirements`, Requirements, {
          method: "PUT",
          body: JSON.stringify({
            items: asks.map((a) => ({ ...a, weight: next[a.id!] ?? a.weight })),
          }),
        });
        const rows = await api(`/jobs/${jobId}/ranking`, Rows);
        if (mine !== latest.current) return; // moved again meanwhile
        setDraft({});
        onSaved(saved.items, rows);
        setNote("Order updated.");
      } catch (error) {
        setNote(message(error));
      }
    }, 350);
  }

  return (
    <details className="rounded-card border border-line bg-sheet">
      <summary className="flex min-h-12 cursor-pointer items-center px-4 py-3 font-semibold after:ml-auto after:size-2 after:rotate-45 after:border-r-2 after:border-b-2 after:border-current after:content-[''] in-open:after:-rotate-135">
        What matters most
      </summary>
      <div className="grid gap-4 px-4 pb-4">
        <p className="text-sm text-muted">
          0 leaves a requirement out of the order, 10 counts most.
        </p>
        {asks.map((a) => {
          const value = draft[a.id!] ?? a.weight;
          return (
            <label key={a.id} className="grid gap-1 text-sm">
              <span className="flex items-baseline justify-between gap-4">
                <span className="min-w-0 break-words">{a.text}</span>
                <output className="font-semibold tabular-nums">{value}</output>
              </span>
              <input
                type="range"
                min={0}
                max={10}
                step={1}
                value={value}
                aria-label={`Weight of: ${a.text}`}
                className="h-11 w-full accent-brand"
                onChange={(e) => change(a.id!, Number(e.target.value))}
              />
            </label>
          );
        })}
        <p role="status" className="min-h-5 text-sm text-muted">
          {note}
        </p>
      </div>
    </details>
  );
}
