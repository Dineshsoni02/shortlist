"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { z } from "zod";
import { Problem } from "@/components/job-tabs";
import { Mark } from "@/components/mark";
import { api, message, Ranked } from "@/lib/api";
import { DECISION, years } from "@/lib/words";

/** Two or three resumes, one requirement at a time, so the eye compares like with like. */
export function Compare({ jobId }: { jobId: string }) {
  const ids = useSearchParams().get("ids") ?? "";
  const [rows, setRows] = useState<Ranked[]>();
  const [problem, setProblem] = useState<string>();

  useEffect(() => {
    let current = true;
    const wanted = ids.split(",").slice(0, 3);
    api(`/jobs/${jobId}/ranking`, z.array(Ranked)).then(
      (all) => current && setRows(all.filter((r) => wanted.includes(r.candidate_id))),
      (error: unknown) => current && setProblem(message(error)),
    );
    return () => {
      current = false;
    };
  }, [jobId, ids]);

  const columns = rows?.length === 3 ? "md:grid-cols-3" : "md:grid-cols-2";
  return (
    <>
      <p className="text-sm">
        <Link
          href={`/jobs/${jobId}/ranking`}
          className="inline-block py-2 text-muted underline underline-offset-4"
        >
          Back to the ranking
        </Link>
      </p>
      <h1 className="mt-1 text-display">Compare</h1>
      <p className="mt-2 max-w-prose text-muted">
        The closest text in each resume, requirement by requirement. &ldquo;Not verified&rdquo; does
        not mean it is missing.
      </p>
      {problem && <Problem title="The resumes could not load" text={problem} />}
      {!rows && !problem && <div className="working mt-8 h-40 rounded-card bg-tint" />}
      {rows && rows.length < 2 && (
        <p className="card mt-6 p-5">Choose two or three resumes in the ranking first.</p>
      )}
      {rows && rows.length > 1 && (
        <div className="mt-8 grid gap-8">
          <div className={`grid gap-4 ${columns}`}>
            {rows.map((r) => (
              <div key={r.candidate_id}>
                <h2 className="text-title">
                  <Link
                    href={`/candidates/${r.candidate_id}/evidence`}
                    className="underline underline-offset-4"
                  >
                    Resume {r.number}
                  </Link>
                </h2>
                <p className="mt-1 text-sm text-muted">
                  Place {r.rank}. {DECISION[r.decision]}. In dated jobs:{" "}
                  {years(r.experience_months, r.experience_approximate)}.
                </p>
              </div>
            ))}
          </div>
          {rows[0].findings.map((first, n) => (
            <section key={first.requirement_id} aria-labelledby={`ask-${n}`}>
              <h2 id={`ask-${n}`} className="border-t border-line pt-4 font-semibold break-words">
                {first.requirement}
              </h2>
              <div className={`mt-3 grid gap-5 ${columns}`}>
                {rows.map((r) => {
                  const f = r.findings.find((x) => x.requirement_id === first.requirement_id);
                  return (
                    <div key={r.candidate_id} className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 text-sm">
                        <span className="font-semibold md:sr-only">Resume {r.number}</span>
                        <Mark verified={f?.verified ?? false} />
                      </p>
                      <p className="mt-2 text-sm break-words whitespace-pre-wrap text-muted">
                        {f?.evidence?.quote ?? "No usable text in this resume."}
                      </p>
                    </div>
                  );
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </>
  );
}
