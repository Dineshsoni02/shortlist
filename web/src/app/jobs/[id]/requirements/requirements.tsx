"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { JobHeader, Problem } from "@/components/job-tabs";
import { api, message, Requirements as Loaded, type Requirement } from "@/lib/api";

type Line = Requirement & { key: string };

const MAX = 300;
const line = (r: Requirement): Line => ({
  ...r,
  key: r.id ?? crypto.randomUUID(),
});
const empty = (): Line => line({ id: null, text: "", must: true, weight: 2 });

export function Requirements({ jobId }: { jobId: string }) {
  const [lines, setLines] = useState<Line[]>();
  const [suggested, setSuggested] = useState<Requirement[]>([]);
  const [problem, setProblem] = useState<string>();
  const [failed, setFailed] = useState<string>();
  const [state, setState] = useState<"clean" | "changed" | "saving" | "saved">("clean");

  useEffect(() => {
    let current = true;
    api(`/jobs/${jobId}/requirements`, Loaded).then(
      (found) => {
        if (!current) return;
        setLines(found.items.map(line));
        setSuggested(found.suggested);
      },
      (error: unknown) => current && setFailed(message(error)),
    );
    return () => {
      current = false;
    };
  }, [jobId]);

  function change(next: Line[]) {
    setLines(next);
    setState("changed");
  }
  const edit = (key: string, part: Partial<Line>) =>
    change(lines!.map((l) => (l.key === key ? { ...l, ...part } : l)));

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setState("saving");
    setProblem(undefined);
    try {
      const items = lines!
        .filter((l) => l.text.trim())
        .map(({ id, text, must, weight }) => ({
          ...(id && { id }),
          text,
          must,
          weight,
        }));
      const found = await api(`/jobs/${jobId}/requirements`, Loaded, {
        method: "PUT",
        body: JSON.stringify({ items }),
      });
      setLines(found.items.map(line));
      setState("saved");
    } catch (error) {
      setProblem(message(error));
      setState("changed");
    }
  }

  const used = new Set(lines?.map((l) => l.text.trim().toLowerCase()));
  const open = suggested.filter((s) => !used.has(s.text.trim().toLowerCase()));

  return (
    <>
      <JobHeader jobId={jobId} />
      {failed && <Problem title="The requirements could not load" text={failed} />}
      {!lines && !failed && <div className="working mt-8 h-40 rounded-card bg-tint" />}
      {lines && (
        <form method="post" onSubmit={save} className="mt-8">
          <h2 className="text-title">What the job asks for</h2>
          <p className="mt-1 max-w-prose text-muted">
            One thing per line, as concrete as you can: a duty, a tool, a number of years, a
            certificate. Each resume is compared with each line.
          </p>
          {lines.length === 0 && (
            <p className="mt-5 text-muted">
              Nothing yet.{" "}
              {open.length > 0
                ? "Pick from the suggestions below, or add your own."
                : "Add the first one."}
            </p>
          )}
          <ul className="mt-5 grid gap-3">
            {lines.map((l, n) => (
              <li key={l.key} className="card grid gap-3 p-4">
                <label className="grid gap-1.5 text-sm font-semibold">
                  Requirement {n + 1}
                  <textarea
                    className="field min-h-12 text-base font-normal [field-sizing:content]"
                    value={l.text}
                    maxLength={MAX}
                    rows={1}
                    onChange={(e) => edit(l.key, { text: e.target.value })}
                  />
                </label>
                <div className="flex flex-wrap items-center justify-between gap-x-4">
                  <label className="flex min-h-11 items-center gap-3 text-sm">
                    <input
                      type="checkbox"
                      className="size-5 accent-brand"
                      checked={l.must}
                      aria-label={`Requirement ${n + 1} is a must-have`}
                      onChange={(e) =>
                        edit(l.key, {
                          must: e.target.checked,
                          weight: e.target.checked ? 2 : 1,
                        })
                      }
                    />
                    Must-have
                  </label>
                  <button
                    type="button"
                    className="min-h-11 px-1 text-sm font-semibold underline underline-offset-4"
                    aria-label={`Remove requirement ${n + 1}`}
                    onClick={() => change(lines.filter((x) => x.key !== l.key))}
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap items-center gap-3">
            <button
              type="button"
              className="button button-quiet"
              disabled={lines.length >= 30}
              onClick={() => change([...lines, empty()])}
            >
              Add a requirement
            </button>
            <button type="submit" className="button button-main" disabled={state !== "changed"}>
              {state === "saving" ? "Saving" : "Save"}
            </button>
            <p role="status" className="text-sm text-muted">
              {state === "saved" && "Saved. New wording is scored in the background."}
              {state === "changed" && "Not saved yet."}
            </p>
          </div>
          {problem && (
            <p role="alert" className="mt-4 rounded-control bg-bad-tint px-3 py-2 text-bad">
              {problem}
            </p>
          )}
          <p className="mt-4 text-sm text-muted">
            A missing must-have is pointed out. It never removes anybody from the list.{" "}
            {state === "saved" && (
              <Link
                href={`/jobs/${jobId}/ranking`}
                className="font-semibold text-ink underline underline-offset-4"
              >
                Go to the ranking
              </Link>
            )}
          </p>

          {open.length > 0 && (
            <section aria-labelledby="suggested" className="mt-10">
              <h2 id="suggested" className="text-title">
                Read from the job description
              </h2>
              <p className="mt-1 text-muted">
                Suggestions by simple rules. Nothing is used until you add and save it.
              </p>
              <ul className="mt-4 divide-y divide-line border-y border-line">
                {open.map((s) => (
                  <li key={s.text} className="flex items-center justify-between gap-4 py-2">
                    <span className="min-w-0 break-words">{s.text}</span>
                    <button
                      type="button"
                      className="button button-quiet shrink-0"
                      aria-label={`Add: ${s.text}`}
                      onClick={() => change([...lines, line(s)])}
                    >
                      Add
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </form>
      )}
    </>
  );
}
