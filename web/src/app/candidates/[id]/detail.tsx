"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { z } from "zod";
import { Delete } from "@/components/delete";
import {
  ApiError,
  api,
  Candidate,
  Confirmed,
  type Field,
  message,
  openOriginal,
  Ranked,
} from "@/lib/api";
import { years } from "@/lib/words";

type Item = {
  item: number;
  kind: string;
  page: number;
  start: number;
  end: number;
  values: Record<string, string>;
};

/** Python counts characters, JavaScript counts UTF-16 units, so cut by character. */
function useCharacters(text: string | null) {
  return useMemo(() => Array.from(text ?? ""), [text]);
}

function group(fields: Field[]): Item[] {
  const items = new Map<number, Item>();
  for (const { item, kind, page, start, end, name, value } of fields) {
    const entry = items.get(item) ?? {
      item,
      kind,
      page,
      start,
      end,
      values: {},
    };
    entry.values[name] = value;
    items.set(item, entry);
  }
  return [...items.values()];
}

export function CandidateDetail({ id }: { id: string }) {
  const [found, setFound] = useState<Candidate>();
  const [problem, setProblem] = useState<string>();
  const [chosen, setChosen] = useState<Item>();
  const mark = useRef<HTMLElement>(null);
  const characters = useCharacters(found?.blind_text ?? null);

  useEffect(() => {
    let stopped = false;
    api(`/candidates/${id}`, Candidate).then(
      (result) => !stopped && setFound(result),
      (error: unknown) => {
        if (stopped) return;
        const missing = error instanceof ApiError && [404, 422].includes(error.status);
        setProblem(
          missing
            ? "There is no such resume. It may have been deleted, or it belongs to another organisation."
            : error instanceof Error
              ? error.message
              : "Something went wrong.",
        );
      },
    );
    return () => {
      stopped = true;
    };
  }, [id]);

  useEffect(() => {
    mark.current?.scrollIntoView({ block: "center" });
  }, [chosen]);

  if (problem) {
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

  const items = group(found.fields);
  const roles = items.filter((i) => i.kind === "role");
  const education = items.filter((i) => i.kind === "education");
  const skills = items.filter((i) => i.kind === "skill");
  const source = (item: Item, label: string, className = "") => (
    <button
      type="button"
      aria-pressed={chosen?.item === item.item}
      aria-label={`${label}. Show where this was read, page ${item.page}`}
      onClick={() => setChosen(item)}
      className={`min-h-11 rounded-control border border-control px-3 py-2 text-left hover:bg-tint aria-pressed:bg-tint aria-pressed:font-semibold ${className}`}
    >
      {label}
    </button>
  );

  return (
    <>
      <p className="text-sm">
        <Link
          href={`/jobs/${found.job_id}`}
          className="inline-block py-2 text-muted underline underline-offset-4"
        >
          Back to the resumes
        </Link>
      </p>
      <h1 className="mt-1 text-display">What was read</h1>
      <p className="mt-2 text-muted">Resume {found.number}</p>

      {found.blind_text === null ? (
        <p role="status" className="card mt-6 p-5">
          {found.status === "failed"
            ? (found.reason ?? "This file could not be read.")
            : "This file is still being read. Come back in a moment."}
        </p>
      ) : (
        <>
          <p className="mt-3 max-w-prose text-muted">
            Names, contact details and other personal details are removed automatically. Some can be
            missed, so read the text before it is scored.
          </p>

          {found.flags.length > 0 && (
            <section
              aria-labelledby="flags"
              className="mt-6 rounded-card bg-warn-tint p-5 text-warn"
            >
              <h2 id="flags" className="text-title">
                {found.needs_review ? "Check this resume" : "Worth knowing"}
              </h2>
              <ul className="mt-2 grid gap-2">
                {found.flags.map((flag, n) => (
                  <li key={n}>
                    {flag.message}
                    {flag.page !== null && ` Page ${flag.page}.`}
                    {flag.detail && <q className="mt-1 block text-sm break-words">{flag.detail}</q>}
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="mt-8 grid items-start gap-8 lg:grid-cols-2">
            <div className="grid gap-8">
              <section aria-labelledby="experience">
                <h2 id="experience" className="text-title">
                  Experience
                </h2>
                <p className="mt-1 text-muted">
                  In total {years(found.experience_months ?? 0, found.experience_approximate)},
                  counted from the dates below
                </p>
                <ul className="mt-3 grid gap-2">
                  {roles.map((item) => (
                    <li key={item.item}>
                      {source(
                        item,
                        [
                          [item.values.title, item.values.company].filter(Boolean).join(", "),
                          [item.values.start, item.values.end].filter(Boolean).join(" to "),
                        ]
                          .filter(Boolean)
                          .join(" · "),
                        "w-full",
                      )}
                    </li>
                  ))}
                  {roles.length === 0 && <li className="text-muted">None recognised.</li>}
                </ul>
              </section>
              <section aria-labelledby="education">
                <h2 id="education" className="text-title">
                  Education
                </h2>
                <ul className="mt-3 grid gap-2">
                  {education.map((item) => (
                    <li key={item.item}>
                      {source(
                        item,
                        [item.values.degree, item.values.institution, item.values.year]
                          .filter(Boolean)
                          .join(", "),
                        "w-full",
                      )}
                    </li>
                  ))}
                  {education.length === 0 && <li className="text-muted">None recognised.</li>}
                </ul>
              </section>
              <section aria-labelledby="skills">
                <h2 id="skills" className="text-title">
                  Skills
                </h2>
                <ul className="mt-3 flex flex-wrap gap-2">
                  {skills.map((item) => (
                    <li key={item.item}>{source(item, item.values.name ?? "")}</li>
                  ))}
                  {skills.length === 0 && <li className="text-muted">None recognised.</li>}
                </ul>
              </section>
            </div>

            <section aria-labelledby="text" className="min-w-0 lg:sticky lg:top-6">
              <h2 id="text" className="text-title">
                Resume text
              </h2>
              <p className="mt-1 text-muted">Choose an item to see where it was read.</p>
              <div
                role="region"
                aria-label="Resume text, personal details removed"
                tabIndex={0}
                className="card mt-3 max-h-[75vh] overflow-y-auto p-5 break-words whitespace-pre-wrap"
              >
                {chosen ? (
                  <>
                    {characters.slice(0, chosen.start).join("")}
                    <mark ref={mark} className="rounded-sm bg-brand px-0.5 text-on-brand">
                      {characters.slice(chosen.start, chosen.end).join("")}
                    </mark>
                    {characters.slice(chosen.end).join("")}
                  </>
                ) : (
                  found.blind_text
                )}
              </div>
              <Check
                found={found}
                onDone={(fresh) => {
                  setChosen(undefined);
                  setFound(fresh);
                }}
              />
            </section>
          </div>
        </>
      )}
      <Original found={found} />
    </>
  );
}

/** The file as it was sent, and the way to get rid of it. */
function Original({ found }: { found: Candidate }) {
  const router = useRouter();
  const [problem, setProblem] = useState<string>();
  return (
    <section aria-labelledby="original" className="mt-12 border-t border-line pt-4">
      <h2 id="original" className="text-title">
        The file itself
      </h2>
      <p className="mt-1 max-w-prose text-muted">
        It shows the name, photo and everything else that is hidden above. Opening it is logged.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1">
        <button
          type="button"
          className="button button-quiet"
          onClick={() => {
            setProblem(undefined);
            openOriginal(found.id).catch((error: unknown) => setProblem(message(error)));
          }}
        >
          Download the original
        </button>
        <Delete
          path={`/candidates/${found.id}`}
          what="this resume"
          detail="The file, everything read from it, its scores and its decisions are deleted for good."
          onDone={() => router.push(`/jobs/${found.job_id}`)}
        />
      </div>
      {problem && (
        <p role="alert" className="mt-3 rounded-control bg-bad-tint px-3 py-2 text-bad">
          {problem}
        </p>
      )}
    </section>
  );
}

/** Scoring stays closed until a person has read the text and said so here. */
function Check({ found, onDone }: { found: Candidate; onDone: (fresh: Candidate) => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [hidden, setHidden] = useState<number>();
  const [next, setNext] = useState<Ranked>();

  // After one check, offer the next: a batch of 100 is 100 of these.
  useEffect(() => {
    if (!found.checked) return;
    let current = true;
    api(`/jobs/${found.job_id}/ranking`, z.array(Ranked)).then(
      (rows) => current && setNext(rows.find((r) => r.state === "needs_check")),
      () => undefined,
    );
    return () => {
      current = false;
    };
  }, [found.checked, found.job_id]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const hide = String(new FormData(form).get("hide"))
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    setBusy(true);
    setProblem(undefined);
    setHidden(undefined);
    try {
      const result = await api(`/candidates/${found.id}/confirm`, Confirmed, {
        method: "POST",
        body: JSON.stringify({ hide }),
      });
      onDone(await api(`/candidates/${found.id}`, Candidate));
      if (hide.length) setHidden(result.hidden);
      form.reset();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      method="post"
      onSubmit={submit}
      className="card mt-4 grid gap-3 p-5"
      aria-labelledby="check"
    >
      <h2 id="check" className="text-title">
        {found.checked ? "Checked" : "Is anything personal left?"}
      </h2>
      <p role="status" className="text-muted">
        {found.checked
          ? "A person has confirmed this text, so it can be scored."
          : "This resume is not scored until you confirm the text above."}
        {hidden !== undefined &&
          ` ${hidden === 0 ? "None of those words are in the text." : hidden === 1 ? "1 place was hidden." : `${hidden} places were hidden.`}`}
      </p>
      <label className="grid gap-1.5 text-sm font-semibold">
        Words to hide, one per line (optional)
        <textarea className="field min-h-20 text-base font-normal" name="hide" />
      </label>
      {problem && (
        <p role="alert" className="rounded-control bg-bad-tint px-3 py-2 text-bad">
          {problem}
        </p>
      )}
      <button
        type="submit"
        disabled={busy}
        className={`button ${found.checked ? "button-quiet" : "button-main"} justify-self-start`}
      >
        {busy ? "Saving" : found.checked ? "Hide and confirm again" : "Confirm the text"}
      </button>
      {found.checked && (
        <p className="flex flex-wrap gap-x-5 gap-y-1">
          {next && (
            <Link
              href={`/candidates/${next.candidate_id}`}
              className="py-2 font-semibold underline underline-offset-4"
            >
              Check the next one, resume {next.number}
            </Link>
          )}
          <Link
            href={`/candidates/${found.id}/evidence`}
            className="py-2 font-semibold underline underline-offset-4"
          >
            Compare with the requirements
          </Link>
        </p>
      )}
    </form>
  );
}
