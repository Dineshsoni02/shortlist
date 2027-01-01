import type { Metadata } from "next";
import Link from "next/link";
import { getAbout } from "@/lib/about";
import { SignInForm } from "./form";

export const metadata: Metadata = { title: "Sign in" };

export default async function SignInPage() {
  const about = await getAbout();
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4 py-12">
      <p className="text-lg font-bold tracking-tight [font-stretch:85%]">shortlist</p>
      <h1 className="mt-6 text-display">Read every resume against what the job needs.</h1>
      <p className="mt-3 text-muted">
        An aid for reading, not for deciding. It never rejects anyone, and a person makes every
        decision.
      </p>
      <SignInForm />
      <p className="mt-6 flex flex-wrap gap-x-5 text-sm">
        {about?.demo && (
          <Link href="/demo" className="py-2 font-semibold underline underline-offset-4">
            Try it without an account
          </Link>
        )}
        <Link href="/privacy" className="py-2 text-muted underline underline-offset-4">
          Privacy and limits
        </Link>
      </p>
    </main>
  );
}
