"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api, Job } from "@/lib/api";

/** Title and the three steps of one job. */
export function JobHeader({ jobId, title }: { jobId: string; title?: string }) {
  const path = usePathname();
  const [loaded, setLoaded] = useState<string>();
  useEffect(() => {
    if (title !== undefined) return;
    let current = true;
    api(`/jobs/${jobId}`, Job).then(
      (job) => current && setLoaded(job.title),
      () => undefined, // the page itself explains what is wrong
    );
    return () => {
      current = false;
    };
  }, [jobId, title]);

  const steps = [
    { href: `/jobs/${jobId}`, label: "Resumes" },
    { href: `/jobs/${jobId}/requirements`, label: "Requirements" },
    { href: `/jobs/${jobId}/ranking`, label: "Ranking" },
  ];
  return (
    <>
      <p className="text-sm">
        <Link href="/" className="inline-block py-2 text-muted underline underline-offset-4">
          All jobs
        </Link>
      </p>
      <h1 className="mt-1 text-display break-words">{title ?? loaded ?? "Loading"}</h1>
      <nav aria-label="This job" className="mt-5 flex gap-1 border-b border-line">
        {steps.map(({ href, label }) => (
          <Link
            key={href}
            href={href}
            aria-current={path === href ? "page" : undefined}
            className="-mb-px border-b-2 border-transparent px-3 py-3 text-muted hover:text-ink aria-[current=page]:border-brand aria-[current=page]:font-semibold aria-[current=page]:text-ink"
          >
            {label}
          </Link>
        ))}
      </nav>
    </>
  );
}

export function Problem({ title, text }: { title: string; text: string }) {
  return (
    <div role="alert" className="card mt-6 max-w-lg p-6">
      <h2 className="text-title">{title}</h2>
      <p className="mt-2 text-muted">{text}</p>
      <button
        type="button"
        className="button button-main mt-5"
        onClick={() => window.location.reload()}
      >
        Try again
      </button>
    </div>
  );
}
