import type { Metadata } from "next";
import { SignInForm } from "./form";

export const metadata: Metadata = { title: "Sign in" };

export default function SignInPage() {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4 py-12">
      <p className="text-lg font-bold tracking-tight [font-stretch:85%]">shortlist</p>
      <h1 className="mt-6 text-display">Read every resume against what the job needs.</h1>
      <p className="mt-3 text-muted">
        An aid for reading, not for deciding. It never rejects anyone, and a person makes every
        decision.
      </p>
      <SignInForm />
    </main>
  );
}
