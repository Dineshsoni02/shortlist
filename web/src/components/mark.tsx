/** Two states only. The model's finer grades were not reliable enough to show (docs/EVALS.md). */
export function Mark({ verified }: { verified: boolean }) {
  return (
    <span
      className={`rounded-full border px-2.5 py-0.5 font-semibold ${
        verified ? "border-brand bg-tint text-good" : "border-control text-muted"
      }`}
    >
      {verified ? "Likely about this" : "Not verified"}
    </span>
  );
}
