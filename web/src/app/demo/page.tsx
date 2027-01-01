import type { Metadata } from "next";
import Link from "next/link";
import { getAbout } from "@/lib/about";
import { StartDemo } from "./start";

export const metadata: Metadata = { title: "Demo" };

export default async function DemoPage({ searchParams }: PageProps<"/demo">) {
  const about = await getAbout();
  const ended = "ended" in (await searchParams);
  return (
    <main className="mx-auto flex min-h-dvh max-w-xl flex-col justify-center px-4 py-12">
      <p className="text-lg font-bold tracking-tight [font-stretch:85%]">shortlist</p>
      {ended && (
        <p role="status" className="mt-6 rounded-control bg-tint px-4 py-3">
          The demo has ended and what you added is being deleted.
        </p>
      )}
      <h1 className="mt-6 text-display">See where a resume answers a job, line by line.</h1>
      {about?.demo ? (
        <>
          <ol className="mt-5 grid list-decimal gap-2 pl-5">
            <li>Paste a job description and pick what matters in it.</li>
            <li>Add up to three resumes. A made-up one is ready for you.</li>
            <li>Check that names and other details are hidden, then see the closest text.</li>
          </ol>
          <p className="mt-5 text-muted">
            What you add is kept for at most {about.demo_minutes} minutes, apart from everything
            else, and then deleted. You can delete it sooner. Use made-up resumes, or your own.
          </p>
          <p className="mt-3 text-muted">
            It is an aid for reading. It can be wrong, it can be unfair, and it has only been tested
            on made-up resumes.
          </p>
          <StartDemo />
        </>
      ) : (
        <p className="mt-5 text-muted">
          {about ? "The demo is switched off here." : "The demo cannot be reached right now."}
        </p>
      )}
      <p className="mt-6 flex flex-wrap gap-x-5 text-sm">
        <Link href="/privacy" className="py-2 text-muted underline underline-offset-4">
          Privacy and limits
        </Link>
        <Link href="/sign-in" className="py-2 text-muted underline underline-offset-4">
          Sign in
        </Link>
      </p>
    </main>
  );
}
