"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { message, startDemo } from "@/lib/api";

export function StartDemo() {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  async function start() {
    setBusy(true);
    setProblem(undefined);
    try {
      await startDemo();
      router.replace("/");
    } catch (error) {
      setProblem(message(error));
      setBusy(false);
    }
  }
  return (
    <div className="mt-8">
      <button type="button" className="button button-main" disabled={busy} onClick={start}>
        {busy ? "Starting" : "Start the demo"}
      </button>
      {problem && (
        <p role="alert" className="mt-4 rounded-control bg-bad-tint px-3 py-2 text-bad">
          {problem}
        </p>
      )}
    </div>
  );
}
