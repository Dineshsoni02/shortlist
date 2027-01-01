import type { Metadata } from "next";
import Link from "next/link";
import { getAbout } from "@/lib/about";

export const metadata: Metadata = { title: "Privacy and limits" };

function Part({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-9 grid gap-3">
      <h2 className="text-title">{title}</h2>
      {children}
    </section>
  );
}

export default async function PrivacyPage() {
  const about = await getAbout();
  const days = about ? `${about.retention_days} days` : "the number of days the operator has set";
  return (
    <main className="mx-auto max-w-2xl px-4 py-10 sm:py-14">
      <Link href="/" className="inline-block py-2 text-lg font-bold tracking-tight">
        shortlist
      </Link>
      <h1 className="mt-4 text-display">Privacy, and what this software cannot do</h1>

      <Part title="What is stored">
        <p>
          The uploaded file, its name, its text, what was read from it, the scores and the decisions
          people made. Files, names and text are encrypted. Each organisation sees only its own.
        </p>
        <p>
          Nothing that is uploaded is used to train a model. System logs hold random ids, not names
          or text.
        </p>
        {about && (
          <p>
            {about.language_model
              ? "Here, resume text with personal details removed as far as possible is sent to a language model at Anthropic to pick out jobs and skills. Some details can remain in it."
              : "Here, no resume text is sent to any other company."}
          </p>
        )}
      </Part>

      <Part title="How long">
        <p>
          Resumes are deleted {days} after they were uploaded. A recruiter can delete a resume or a
          whole job at any time. What was read from it, its scores and its decisions go with it.
          Backups can hold a copy for up to 7 days more. A record that a resume with a certain
          random id existed stays in the activity log.
        </p>
        {about?.demo && (
          <p>
            Anything added in the demo is deleted after at most {about.demo_minutes} minutes, or
            when you end the demo. A backup made in between can hold it for up to 7 days.
          </p>
        )}
      </Part>

      <Part title="If your resume is in here">
        <p>
          You have rights over your data. Ask the company you applied to: to see it, to correct it,
          to delete it, or to have a person look at your application. They decide what is uploaded
          and answer for it.
        </p>
      </Part>

      <Part title="What it cannot do">
        <p>
          It orders resumes by how close their text is to what the job asks for. It never rejects
          anybody: a person reads and decides.
        </p>
        <p>
          The order can be unfair. Names, gender, age and similar details are hidden before scoring,
          but not all are found, and colleges, gaps and dates can hint at them. Whether groups of
          people are treated equally has not been measured.
        </p>
        <p>
          It has only been tested on made-up resumes whose grades came from AI, not from people. It
          misses skills that are described in unusual words. It reads English only.
        </p>
        <p>
          Many places have rules for software that helps to choose people for jobs. Whoever uses
          this has to follow them. This page is not legal advice.
        </p>
      </Part>
    </main>
  );
}
