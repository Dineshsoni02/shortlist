"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { z } from "zod";
import { Decide } from "@/components/decide";
import { Mark } from "@/components/mark";
import { api, Candidate, type Finding, message, Ranked } from "@/lib/api";
import { asksForYears, DECISION, years } from "@/lib/words";

const Rows = z.array(Ranked);
const SUSPICIOUS = ["gives_orders", "hidden_text", "hard_to_see"];

export function Evidence({ id }: { id: string }) {
  const [found, setFound] = useState<Candidate>();
  const [row, setRow] = useState<Ranked>();
  const [problem, setProblem] = useState<string>();
  const [chosen, setChosen] = useState<string>();
  const mark = useRef<HTMLElement>(null);
  // Python counts characters, JavaScript counts UTF-16 units, so cut by character.
  const characters = useMemo(() => Array.from(found?.blind_text ?? ""), [found?.blind_text]);

  const load = useCallback(async () => {
    try {
      const candidate = await api(`/candidates/${id}`, Candidate);
      const rows = await api(`/jobs/${candidate.job_id}/ranking`, Rows);
      setFound(candidate);
      setRow(rows.find((r) => r.candidate_id === id));
    } catch (error) {
      setProblem(message(error));
    }
  }, [id]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- state is set after the reply
    void load();
  }, [load]);
  const waiting = row?.state === "waiting";
  useEffect(() => {
    if (!waiting) return;
    const timer = setInterval(load, 2000);
    return () => clearInterval(timer);
  }, [load, waiting]);
  useEffect(() => {
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    mark.current?.scrollIntoView({
      block: "center",
      behavior: still ? "auto" : "smooth",
    });
  }, [chosen]);

  if (problem && !found) {
    return (
      <div role="alert" className="card max-w-lg p-6">
        <h1 className="text-title">This resume could not load</h1>
        <p className="mt-2 text-muted">{problem}</p>
        <Link href="/" className="button button-main mt-5">
          Back to jobs
        </Link>
      </div>
    );
  }
  if (!found) return <div className="working h-40 rounded-card bg-tint" />;

  const findings = row?.findings ?? [];
  const evidence = findings.find((f) => f.requirement_id === chosen)?.evidence;
  const flags = found.flags.filter((f) => SUSPICIOUS.includes(f.code));

  return (
    <>
      <p className="text-sm">
        <Link
          href={`/jobs/${found.job_id}/ranking`}
          className="inline-block py-2 text-muted underline underline-offset-4"
        >
          Back to the ranking
        </Link>
      </p>
      <h1 className="mt-1 text-display">Resume {found.number}</h1>
      <p className="mt-2 text-muted">
        {row?.rank ? `Place ${row.rank} in the order. ` : "Not in the order yet. "}
        <Link href={`/candidates/${id}`} className="text-ink underline underline-offset-4">
          See everything that was read
        </Link>
      </p>

      {flags.length > 0 && (
        <section aria-labelledby="flags" className="mt-6 rounded-card bg-warn-tint p-5 text-warn">
          <h2 id="flags" className="text-title">
            Look at this first
          </h2>
          <ul className="mt-2 grid gap-2">
            {flags.map((flag, n) => (
              <li key={n}>
                {flag.message}
                {flag.detail && <q className="mt-1 block text-sm break-words">{flag.detail}</q>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="mt-8 grid items-start gap-8 md:grid-cols-2">
        <section aria-labelledby="asks" className="min-w-0">
          <h2 id="asks" className="text-title">
            Requirements
          </h2>
          <p className="mt-1 text-muted">
            For each one, the closest text a small model found. It misses things, so read the resume
            too.
          </p>
          {findings.length === 0 && (
            <p className="card mt-4 p-5">
              {row?.state === "needs_check" ? (
                <>
                  Not compared yet.{" "}
                  <Link
                    href={`/candidates/${id}`}
                    className="font-semibold underline underline-offset-4"
                  >
                    Read the text and confirm it first
                  </Link>
                  .
                </>
              ) : (
                <span role="status">
                  {row?.state === "failed"
                    ? "This resume could not be compared. Confirm its text again to retry."
                    : "Not compared yet. It takes a few seconds once the job has requirements. This page updates itself."}
                </span>
              )}
            </p>
          )}
          <ul className="mt-4 grid gap-2">
            {findings.map((f) => (
              <li key={f.requirement_id}>
                <Ask
                  finding={f}
                  total={years(found.experience_months ?? 0, found.experience_approximate)}
                  open={chosen === f.requirement_id}
                  onChoose={() => setChosen(f.requirement_id)}
                />
              </li>
            ))}
          </ul>
        </section>

        <section aria-labelledby="text" className="min-w-0 md:sticky md:top-6">
          <h2 id="text" className="text-title">
            Resume text
          </h2>
          <div
            role="region"
            aria-label="Resume text, personal details removed"
            tabIndex={0}
            className="card mt-3 max-h-[60vh] overflow-y-auto p-5 break-words whitespace-pre-wrap"
          >
            {evidence ? (
              <>
                {characters.slice(0, evidence.start).join("")}
                <mark ref={mark} className="rounded-sm bg-tint text-ink outline-2 outline-brand">
                  {characters.slice(evidence.start, evidence.end).join("")}
                </mark>
                {characters.slice(evidence.end).join("")}
              </>
            ) : (
              (found.blind_text ?? "This file could not be read.")
            )}
          </div>
        </section>
      </div>

      <div className="mt-8 grid max-w-2xl gap-6">
        {found.checked && (
          <Decide candidateId={id} number={found.number} current={found.decision} onDone={load} />
        )}
        {found.history.length > 0 && (
          <section aria-labelledby="history">
            <h2 id="history" className="text-title">
              Earlier decisions
            </h2>
            <ol className="mt-2 grid gap-1 text-muted">
              {found.history.map((h) => (
                <li key={h.at} className="break-words">
                  {DECISION[h.status]}, {new Date(h.at).toLocaleString()}
                  {h.by && `, by ${h.by}`}
                </li>
              ))}
            </ol>
          </section>
        )}
      </div>
    </>
  );
}

function Ask({
  finding,
  total,
  open,
  onChoose,
}: {
  finding: Finding;
  total: string;
  open: boolean;
  onChoose: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={open}
      disabled={!finding.evidence}
      onClick={onChoose}
      className="card grid w-full gap-1.5 p-4 text-left enabled:hover:bg-tint aria-pressed:border-brand"
    >
      <span className="font-semibold break-words">{finding.requirement}</span>
      <span className="flex flex-wrap items-center gap-2 text-sm">
        <Mark verified={finding.verified} />
        {finding.must && <span className="text-muted">Must-have</span>}
      </span>
      {finding.evidence && (
        <span className="line-clamp-3 text-sm break-words text-muted">
          Closest text: {finding.evidence.quote}
        </span>
      )}
      {asksForYears(finding.requirement) && (
        <span className="text-sm text-muted">
          Time in all dated jobs together: {total}. Whether it is the right kind of work is for you
          to judge.
        </span>
      )}
    </button>
  );
}
