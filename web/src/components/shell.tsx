"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useRef, useState } from "react";
import { ApiError, api, JobPage, me, signOut, type Job } from "@/lib/api";

const DemoUntil = createContext<string | null>(null);
/** When this visitor's demo ends, or null for a real account. */
export const useDemo = () => useContext(DemoUntil);

function toggleTheme() {
  const root = document.documentElement;
  const next = root.dataset.theme === "dark" ? "light" : "dark";
  root.dataset.theme = next;
  document.cookie = `theme=${next}; path=/; max-age=31536000; samesite=lax`;
}

/** Frame for signed-in pages: header, command palette, and the sign-in check. */
export function Shell({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<Awaited<ReturnType<typeof me>>>();
  const [problem, setProblem] = useState<string>();
  const palette = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    me().then(setUser, (error: unknown) => {
      if (error instanceof ApiError && error.status === 401) router.replace("/sign-in");
      else setProblem(error instanceof Error ? error.message : "Something went wrong.");
    });
  }, [router]);

  async function leave() {
    await signOut().catch(() => undefined);
    router.replace(demo ? "/demo?ended" : "/sign-in");
  }

  const demo = user?.demo_until ?? null;
  return (
    <DemoUntil value={demo}>
      <a
        href="#main"
        className="button button-main fixed top-2 left-2 z-20 -translate-y-20 focus:translate-y-0"
      >
        Skip to content
      </a>
      <header className="border-b border-line bg-sheet">
        <div className="mx-auto flex min-h-14 max-w-4xl flex-wrap items-center gap-x-2 gap-y-1 px-4 py-1.5">
          <Link
            href="/"
            className="mr-auto py-2 text-lg font-bold tracking-tight [font-stretch:85%]"
          >
            shortlist
          </Link>
          <button
            type="button"
            className="min-h-11 rounded-control px-3 text-sm hover:bg-tint"
            onClick={() => palette.current?.showModal()}
          >
            Go to
            <kbd className="ml-2 hidden rounded border border-line px-1.5 py-0.5 font-sans text-xs text-muted sm:inline">
              Ctrl K
            </kbd>
          </button>
          <button
            type="button"
            className="min-h-11 rounded-control px-3 text-sm hover:bg-tint"
            onClick={toggleTheme}
          >
            Theme
          </button>
          <button
            type="button"
            className="min-h-11 rounded-control px-3 text-sm hover:bg-tint"
            onClick={leave}
          >
            {demo ? "End demo" : "Sign out"}
          </button>
        </div>
        {demo && (
          <p className="border-t border-line bg-tint px-4 py-2 text-center text-sm">
            Demo. Everything you add is deleted at{" "}
            {new Date(demo).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}, or as
            soon as you end it.
          </p>
        )}
      </header>
      <main id="main" className="mx-auto max-w-4xl px-4 py-8 sm:py-12">
        {problem ? (
          <div role="alert" className="card max-w-lg p-6">
            <h1 className="text-title">The page could not load</h1>
            <p className="mt-2 text-muted">{problem}</p>
            <button
              type="button"
              className="button button-main mt-5"
              onClick={() => window.location.reload()}
            >
              Try again
            </button>
          </div>
        ) : user ? (
          children
        ) : (
          <p role="status" className="text-muted">
            Loading
          </p>
        )}
      </main>
      <footer className="mx-auto max-w-4xl px-4 pb-8 text-sm text-muted">
        <Link href="/privacy" className="inline-block py-2 underline underline-offset-4">
          Privacy, and what this software cannot do
        </Link>
      </footer>
      <Palette dialog={palette} onTheme={toggleTheme} onLeave={leave} />
    </DemoUntil>
  );
}

type Command = { label: string; hint: string; run: () => void };

function Palette({
  dialog,
  onTheme,
  onLeave,
}: {
  dialog: React.RefObject<HTMLDialogElement | null>;
  onTheme: () => void;
  onLeave: () => void;
}) {
  const router = useRouter();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!dialog.current?.open) dialog.current?.showModal();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [dialog]);

  const commands: Command[] = [
    { label: "All jobs", hint: "Page", run: () => router.push("/") },
    ...jobs.map((job) => ({
      label: job.title,
      hint: "Job",
      run: () => router.push(`/jobs/${job.id}`),
    })),
    { label: "Switch light or dark theme", hint: "Action", run: onTheme },
    { label: "Sign out", hint: "Action", run: onLeave },
  ];
  const shown = commands.filter((c) => c.label.toLowerCase().includes(query.trim().toLowerCase()));
  const current = Math.min(active, Math.max(shown.length - 1, 0));

  function choose(command: Command | undefined) {
    if (!command) return;
    dialog.current?.close();
    command.run();
  }

  return (
    <dialog
      ref={dialog}
      aria-label="Go to a job or run an action"
      className="mx-auto mt-[12vh] w-[min(32rem,calc(100vw-2rem))] rounded-card border border-line bg-sheet p-0 text-ink"
      onToggle={(event) => {
        if (event.currentTarget.open) {
          api("/jobs", JobPage).then(
            (page) => setJobs(page.items),
            () => undefined,
          );
        } else {
          setQuery("");
          setActive(0);
        }
      }}
      onClick={(event) => event.target === event.currentTarget && event.currentTarget.close()}
    >
      <input
        autoFocus
        role="combobox"
        aria-expanded="true"
        aria-controls="palette-list"
        aria-activedescendant={shown.length ? `palette-${current}` : undefined}
        aria-label="Search jobs and actions"
        placeholder="Search jobs and actions"
        className="w-full border-b border-line bg-transparent px-4 py-4 outline-none"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
        }}
        onKeyDown={(event) => {
          const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
          if (step && shown.length) {
            event.preventDefault();
            setActive((current + step + shown.length) % shown.length);
          } else if (event.key === "Enter") {
            event.preventDefault();
            choose(shown[current]);
          }
        }}
      />
      <ul
        id="palette-list"
        role="listbox"
        aria-label="Results"
        className="max-h-72 overflow-auto p-2"
      >
        {shown.map((command, index) => (
          <li
            key={`${command.hint}-${command.label}-${index}`}
            id={`palette-${index}`}
            role="option"
            aria-selected={index === current}
            className="flex cursor-pointer items-baseline justify-between gap-4 rounded-control px-3 py-2.5 aria-selected:bg-tint"
            onMouseMove={() => setActive(index)}
            onClick={() => choose(command)}
          >
            <span className="truncate">{command.label}</span>
            <span className="text-sm text-muted">{command.hint}</span>
          </li>
        ))}
      </ul>
      {shown.length === 0 && <p className="px-5 pb-5 text-muted">Nothing matches that.</p>}
    </dialog>
  );
}
