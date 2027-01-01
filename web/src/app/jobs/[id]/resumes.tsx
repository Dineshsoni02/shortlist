"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Delete } from "@/components/delete";
import { JobHeader } from "@/components/job-tabs";
import { useDemo } from "@/components/shell";
import {
  ApiError,
  api,
  Job,
  ProgressEvent,
  ResumePage,
  uploadResume,
  type Resume,
} from "@/lib/api";

const MAX_BYTES = 5 * 1024 * 1024;
const PARALLEL = 3;

/** A file the browser is still sending, or that the server would not take. */
type Sending = {
  key: string;
  file: File;
  share: number;
  state: "waiting" | "sending" | "refused";
  reason?: string;
  canRetry?: boolean;
};

const SENDING = {
  waiting: "Waiting to upload",
  sending: "Uploading",
  refused: "Not added",
};
const STAGES: Record<string, string> = {
  queued: "Waiting",
  reading: "Reading",
  extracting: "Picking out details",
  ready: "Read",
  needs_check: "Read, needs a check",
  stored: "Stored",
};

export function Resumes({ jobId }: { jobId: string }) {
  const router = useRouter();
  const demo = useDemo();
  const [title, setTitle] = useState<string>();
  const [resumes, setResumes] = useState<Resume[]>();
  const [sending, setSending] = useState<Sending[]>([]);
  const [problem, setProblem] = useState<{ status: number; text: string }>();
  const [connected, setConnected] = useState(true);
  const queue = useRef<Sending[]>([]);
  const running = useRef(0);
  // A progress event can arrive before the upload's own reply. Keep the latest per file.
  const early = useRef(new Map<string, { status: Resume["status"] }>());

  // Load everything, then follow the stream from exactly where the list was read.
  useEffect(() => {
    let source: EventSource | undefined;
    let stopped = false;
    async function start() {
      try {
        const job = await api(`/jobs/${jobId}`, Job);
        const all: Resume[] = [];
        let after = 0;
        let position: number | undefined;
        for (;;) {
          const page = await api(`/jobs/${jobId}/resumes?limit=200&after=${after}`, ResumePage);
          all.push(...page.items);
          position ??= page.last_event_id;
          if (page.next === null) break;
          after = page.next;
        }
        if (stopped) return;
        setTitle(job.title);
        setResumes(all);
        source = new EventSource(`/api/jobs/${jobId}/events?after=${position}`);
        source.onopen = () => setConnected(true);
        source.onerror = () => setConnected(false);
        source.addEventListener("progress", (message: MessageEvent<string>) => {
          const event = ProgressEvent.parse(JSON.parse(message.data));
          early.current.set(event.id, event);
          setResumes((old) => old?.map((r) => (r.id === event.id ? { ...r, ...event } : r)));
        });
      } catch (error) {
        if (stopped) return;
        setProblem({
          status: error instanceof ApiError ? error.status : 0,
          text: error instanceof Error ? error.message : "Something went wrong.",
        });
      }
    }
    void start();
    return () => {
      stopped = true;
      source?.close();
    };
  }, [jobId]);

  const patch = (key: string, change: Partial<Sending>) =>
    setSending((old) => old.map((s) => (s.key === key ? { ...s, ...change } : s)));

  function pump() {
    while (running.current < PARALLEL && queue.current.length) {
      const item = queue.current.shift()!;
      running.current += 1;
      patch(item.key, { state: "sending", reason: undefined, share: 0 });
      uploadResume(jobId, item.file, item.key, (share) => patch(item.key, { share }))
        .then(
          (saved) => {
            const latest = { ...saved, ...early.current.get(saved.id) };
            setSending((old) => old.filter((s) => s.key !== item.key));
            setResumes((old = []) =>
              old.some((r) => r.id === saved.id)
                ? old.map((r) => (r.id === saved.id ? { ...r, already_had: true } : r))
                : [...old, latest],
            );
          },
          (error: unknown) =>
            patch(item.key, {
              state: "refused",
              reason: error instanceof Error ? error.message : "The upload failed.",
              canRetry: error instanceof ApiError && [0, 429, 500, 502, 503].includes(error.status),
            }),
        )
        .finally(() => {
          running.current -= 1;
          pump();
        });
    }
  }

  function add(files: Iterable<File>) {
    const items = [...files].map<Sending>((file) => {
      const item = { key: crypto.randomUUID(), file, share: 0 };
      return file.size > MAX_BYTES
        ? { ...item, state: "refused", reason: "Too large. The limit is 5 MB." }
        : { ...item, state: "waiting" };
    });
    setSending((old) => [...old, ...items]);
    queue.current.push(...items.filter((i) => i.state === "waiting"));
    pump();
  }

  function retry(item: Sending) {
    queue.current.push(item); // the same key, so the server never stores it twice
    patch(item.key, { state: "waiting", reason: undefined });
    pump();
  }

  if (problem) {
    return (
      <div role="alert" className="card max-w-lg p-6">
        <h1 className="text-title">
          {problem.status === 404 || problem.status === 422
            ? "No such job"
            : "The job could not load"}
        </h1>
        <p className="mt-2 text-muted">
          {problem.status === 404 || problem.status === 422
            ? "It may have been deleted, or it belongs to another organisation."
            : problem.text}
        </p>
        <Link href="/" className="button button-main mt-5">
          Back to jobs
        </Link>
      </div>
    );
  }

  const done = resumes?.filter((r) => r.status === "succeeded").length ?? 0;
  const failed =
    (resumes?.filter((r) => r.status === "failed").length ?? 0) +
    sending.filter((s) => s.state === "refused").length;
  const total = (resumes?.length ?? 0) + sending.length;

  // Problems first. Files being sent sit last, where they stay once the server has them.
  const refused = sending.filter((s) => s.state === "refused");
  const inFlight = sending.filter((s) => s.state !== "refused");
  const sendingRow = (item: Sending) => (
    <Row key={item.key}>
      <FileLine
        name={item.file.name}
        label={SENDING[item.state]}
        tone={item.state === "refused" ? "bad" : "busy"}
        percent={item.state === "refused" ? null : item.share * 100}
        reason={item.reason}
      >
        {item.canRetry && item.state === "refused" && (
          <button
            type="button"
            className="min-h-11 px-1 font-semibold underline"
            onClick={() => retry(item)}
          >
            Try again
          </button>
        )}
      </FileLine>
    </Row>
  );

  return (
    <>
      <JobHeader jobId={jobId} title={title ?? "Loading"} />

      <DropZone onFiles={add} />
      {demo && <Sample onFile={(file) => add([file])} />}

      {!connected && resumes && (
        <p role="status" className="mt-4 rounded-control bg-warn-tint px-4 py-3 text-warn">
          Live updates are paused. Reconnecting; nothing is lost.
        </p>
      )}

      <section aria-labelledby="files-title" className="mt-10">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4">
          <h2 id="files-title" className="text-title">
            Resumes
          </h2>
          <p role="status" className="text-sm text-muted tabular-nums">
            {total > 0 &&
              `${done} of ${total} done${failed ? `, ${failed} ${failed === 1 ? "needs" : "need"} attention` : ""}`}
          </p>
        </div>
        {resumes && total === 0 && (
          <p className="mt-4 text-muted">Nothing here yet. Files you add appear in this list.</p>
        )}
        {!resumes && <div className="working mt-4 h-24 rounded-card bg-tint" />}
        <ul className="mt-4 grid gap-2">
          <AnimatePresence initial={false}>
            {refused.map(sendingRow)}
            {resumes?.map((resume) => (
              <Row key={resume.id}>
                <FileLine
                  name={resume.filename}
                  label={
                    resume.status === "failed"
                      ? "Cannot read"
                      : (STAGES[resume.stage] ?? resume.stage)
                  }
                  tone={
                    resume.status === "failed"
                      ? "bad"
                      : resume.stage === "needs_check"
                        ? "warn"
                        : resume.status === "succeeded"
                          ? "good"
                          : "busy"
                  }
                  percent={
                    resume.status === "running" || resume.status === "queued"
                      ? resume.progress
                      : null
                  }
                  reason={resume.reason}
                  note={
                    resume.already_had
                      ? "You already had this file, so it was not processed again."
                      : undefined
                  }
                >
                  {resume.status === "succeeded" && (
                    <Link
                      href={`/candidates/${resume.id}`}
                      aria-label={`See what was read from ${resume.filename}`}
                      className="inline-flex min-h-11 items-center font-semibold underline underline-offset-4"
                    >
                      See what was read
                    </Link>
                  )}
                  {resume.status === "failed" && (
                    <Delete
                      path={`/candidates/${resume.id}`}
                      what={resume.filename}
                      detail="The file is deleted for good."
                      onDone={() => setResumes((old) => old?.filter((r) => r.id !== resume.id))}
                    />
                  )}
                </FileLine>
              </Row>
            ))}
            {inFlight.map(sendingRow)}
          </AnimatePresence>
        </ul>
      </section>
      <div className="mt-12 border-t border-line pt-4">
        <Delete
          path={`/jobs/${jobId}`}
          what="this job"
          detail={`The job${total ? `, its ${total === 1 ? "resume" : `${total} resumes`}` : ""} and every score and decision are deleted for good.`}
          onDone={() => router.push("/")}
        />
      </div>
    </>
  );
}

/** So that a visitor does not have to bring a real person's resume. */
function Sample({ onFile }: { onFile: (file: File) => void }) {
  const [problem, setProblem] = useState(false);
  async function add() {
    setProblem(false);
    try {
      const reply = await fetch("/sample-resume.pdf");
      if (!reply.ok) throw new Error();
      onFile(new File([await reply.blob()], "made-up-resume.pdf"));
    } catch {
      setProblem(true);
    }
  }
  return (
    <p className="mt-3 text-sm text-muted">
      No resume at hand?{" "}
      <button
        type="button"
        className="min-h-11 font-semibold text-ink underline underline-offset-4"
        onClick={add}
      >
        Use a made-up one
      </button>
      {problem && " It could not be loaded. Try again."}
    </p>
  );
}

function Row({ children }: { children: React.ReactNode }) {
  // Motion's own setting still places the first frame off its final position, so skip it.
  if (useReducedMotion()) return <li className="card px-4 py-3">{children}</li>;
  return (
    <motion.li
      layout="position"
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      className="card px-4 py-3"
    >
      {children}
    </motion.li>
  );
}

const TONES = {
  bad: "bg-bad-tint text-bad",
  good: "bg-tint text-good",
  warn: "bg-warn-tint text-warn",
  busy: "bg-tint text-ink",
};

function FileLine({
  name,
  label,
  tone,
  percent,
  reason,
  note,
  children,
}: {
  name: string;
  label: string;
  tone: keyof typeof TONES;
  percent: number | null;
  reason?: string | null;
  note?: string;
  children?: React.ReactNode;
}) {
  return (
    <>
      <div className="flex items-center justify-between gap-3">
        <span className="min-w-0 font-medium break-words">{name}</span>
        <span className={`shrink-0 rounded-full px-2.5 py-1 text-sm font-semibold ${TONES[tone]}`}>
          {label}
        </span>
      </div>
      {percent !== null && (
        <div
          role="progressbar"
          aria-label={`${name}: ${label}`}
          aria-valuenow={Math.round(percent)}
          aria-valuemin={0}
          aria-valuemax={100}
          className="mt-3 h-1 overflow-hidden rounded-full bg-tint"
        >
          <motion.div
            className="h-full origin-left rounded-full bg-brand"
            initial={false}
            animate={{ scaleX: Math.max(percent, 3) / 100 }}
          />
        </div>
      )}
      {reason && <p className="mt-1.5 text-sm text-bad">{reason}</p>}
      {note && <p className="mt-1.5 text-sm text-muted">{note}</p>}
      {children}
    </>
  );
}

function DropZone({ onFiles }: { onFiles: (files: Iterable<File>) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  return (
    <div
      className={`mt-6 rounded-card border-2 border-dashed px-5 py-8 text-center ${
        over ? "border-brand bg-tint" : "border-control bg-sheet"
      }`}
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        onFiles(event.dataTransfer.files);
      }}
    >
      <p className="text-lg font-semibold">Drop resumes here</p>
      <p className="mt-1 text-sm text-muted">PDF or Word (.docx), up to 5 MB and 20 pages each</p>
      <input
        ref={input}
        type="file"
        multiple
        accept=".pdf,.docx"
        className="sr-only"
        tabIndex={-1}
        aria-label="Resume files"
        onChange={(event) => {
          onFiles([...(event.target.files ?? [])]);
          event.target.value = "";
        }}
      />
      <button
        type="button"
        className="button button-main mt-5"
        onClick={() => input.current?.click()}
      >
        Choose files
      </button>
    </div>
  );
}
