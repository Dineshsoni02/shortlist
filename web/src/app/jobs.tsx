"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useDemo } from "@/components/shell";
import { api, Job, JobPage, type Job as JobType } from "@/lib/api";

const text = (error: unknown) =>
  error instanceof Error ? error.message : "Something went wrong. Try again.";

export function Jobs() {
  const [jobs, setJobs] = useState<JobType[]>();
  const [next, setNext] = useState<number | null>(null);
  const [problem, setProblem] = useState<string>();

  async function load(before?: number) {
    setProblem(undefined);
    try {
      const page = await api(`/jobs${before ? `?before=${before}` : ""}`, JobPage);
      setJobs((old) => (before ? [...(old ?? []), ...page.items] : page.items));
      setNext(page.next);
    } catch (error) {
      setProblem(text(error));
    }
  }

  useEffect(() => {
    let current = true;
    api("/jobs", JobPage).then(
      (page) => {
        if (!current) return;
        setJobs(page.items);
        setNext(page.next);
      },
      (error: unknown) => current && setProblem(text(error)),
    );
    return () => {
      current = false;
    };
  }, []);

  return (
    <div className="grid gap-10 md:grid-cols-[1fr_20rem] md:items-start">
      <section aria-labelledby="jobs-title" className="min-w-0">
        <h1 id="jobs-title" className="text-display">
          Jobs
        </h1>
        {problem && (
          <div role="alert" className="mt-6 rounded-card bg-bad-tint p-4 text-bad">
            <p>{problem}</p>
            <button type="button" className="mt-2 font-semibold underline" onClick={() => load()}>
              Try again
            </button>
          </div>
        )}
        {!jobs && !problem && (
          <div role="status" className="mt-6 grid gap-3">
            <span className="sr-only">Loading jobs</span>
            {[0, 1, 2].map((n) => (
              <div key={n} className="working h-16 rounded-card bg-tint" />
            ))}
          </div>
        )}
        {jobs?.length === 0 && (
          <p className="mt-6 text-muted">
            No jobs yet. Create one, then add the resumes you want to read for it.
          </p>
        )}
        {jobs && jobs.length > 0 && (
          <ul className="mt-6 divide-y divide-line border-y border-line">
            {jobs.map((job) => (
              <li key={job.id}>
                <Link
                  href={`/jobs/${job.id}`}
                  className="flex min-h-16 items-center justify-between gap-4 px-1 py-3 hover:bg-tint"
                >
                  <span className="min-w-0 text-lg font-semibold break-words">{job.title}</span>
                  <span className="shrink-0 text-sm text-muted tabular-nums">
                    {job.resumes === 1 ? "1 resume" : `${job.resumes} resumes`}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
        {next !== null && (
          <button type="button" className="button button-quiet mt-4" onClick={() => load(next)}>
            Show more
          </button>
        )}
      </section>
      <NewJob />
    </div>
  );
}

const SAMPLE_JOB = {
  title: "Backend engineer",
  description: `We run the order system of a chain of bakeries.

Requirements:
- Has built backend services in Python
- Works with PostgreSQL every day
- Has run services in production and been on call
- Experience with Kafka or another message queue

Nice to have:
- Has mentored junior engineers`,
};

function NewJob() {
  const router = useRouter();
  const demo = useDemo();
  const form = useRef<HTMLFormElement>(null);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  // The same key on a retry, so a lost reply cannot create a second job.
  const attempt = useRef({ body: "", key: "" });

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const body = JSON.stringify({
      title: data.get("title"),
      description: data.get("description"),
      entitled: data.get("entitled") === "on",
    });
    if (attempt.current.body !== body) attempt.current = { body, key: crypto.randomUUID() };
    setBusy(true);
    setProblem(undefined);
    try {
      const job = await api("/jobs", Job, {
        method: "POST",
        body,
        headers: { "Idempotency-Key": attempt.current.key },
      });
      router.push(`/jobs/${job.id}`);
    } catch (error) {
      setProblem(text(error));
      setBusy(false);
    }
  }

  return (
    <form ref={form} method="post" onSubmit={submit} className="card grid gap-4 p-5" aria-labelledby="new-job">
      <h2 id="new-job" className="text-title">
        New job
      </h2>
      {demo && (
        <button
          type="button"
          className="min-h-11 text-left text-sm font-semibold underline underline-offset-4"
          onClick={() => {
            for (const name of ["title", "description"] as const)
              (form.current?.elements.namedItem(name) as HTMLInputElement).value = SAMPLE_JOB[name];
          }}
        >
          Fill in a made-up job
        </button>
      )}
      <label className="grid gap-1.5 text-sm font-semibold">
        Title
        <input className="field text-base font-normal" name="title" required maxLength={200} />
      </label>
      <label className="grid gap-1.5 text-sm font-semibold">
        Job description
        <textarea className="field min-h-28 text-base font-normal" name="description" maxLength={20000} />
      </label>
      <label className="flex gap-3 text-sm">
        <input type="checkbox" name="entitled" required className="mt-0.5 size-5 shrink-0 accent-brand" />
        I am entitled to process the resumes I upload for this job.
      </label>
      {problem && (
        <p role="alert" className="rounded-control bg-bad-tint px-3 py-2 text-bad">
          {problem}
        </p>
      )}
      <button type="submit" className="button button-main" disabled={busy}>
        {busy ? "Creating" : "Create job"}
      </button>
    </form>
  );
}
