"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { signIn } from "@/lib/api";

export function SignInForm() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setProblem(undefined);
    try {
      await signIn(String(data.get("email")), String(data.get("password")));
      router.replace("/");
    } catch (error) {
      setProblem(error instanceof Error ? error.message : "Something went wrong. Try again.");
      setBusy(false);
    }
  }

  // method="post" so that a submit before the script loads never puts the password in the URL.
  return (
    <form method="post" onSubmit={submit} className="card mt-8 grid gap-4 p-5 sm:p-6">
      <label className="grid gap-1.5 text-sm font-semibold">
        Work email
        <input className="field text-base font-normal" name="email" type="email" autoComplete="username" required />
      </label>
      <label className="grid gap-1.5 text-sm font-semibold">
        Password
        <input
          className="field text-base font-normal"
          name="password"
          type="password"
          autoComplete="current-password"
          required
        />
      </label>
      {problem && (
        <p role="alert" className="rounded-control bg-bad-tint px-3 py-2 text-bad">
          {problem}
        </p>
      )}
      <button type="submit" className="button button-main" disabled={busy}>
        {busy ? "Signing in" : "Sign in"}
      </button>
    </form>
  );
}
