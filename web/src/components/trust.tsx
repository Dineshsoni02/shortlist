/** What the ranking can and cannot do, next to the ranking itself. Numbers: docs/EVALS.md. */
export function Trust() {
  return (
    <details className="group rounded-card border border-line bg-sheet">
      <summary className="flex min-h-12 cursor-pointer items-center px-4 py-3 font-semibold after:ml-auto after:size-2 after:rotate-45 after:border-r-2 after:border-b-2 after:border-current after:content-[''] in-open:after:-rotate-135">
        How far to trust this order
      </summary>
      <div className="grid max-w-prose gap-3 px-4 pb-4 text-muted">
        <p>
          It is an aid for deciding what to read first. A person has to read each resume and make
          every decision.
        </p>
        <p>
          A small model looks for the closest text to each requirement. It often misses things that
          are there, so &ldquo;not verified&rdquo; does not mean that something is missing.
        </p>
        <p>
          Names, gender, age and similar details are removed before scoring, as far as they are
          recognised. Colleges, gaps and dates stay and can hint at them. The order can be unfair in
          ways nobody has measured.
        </p>
        <p>
          A resume can contain text aimed at the software, even in plain sight. Most of it is not
          recognised. In a test, such sentences changed a resume&rsquo;s place in 33 of 555 tries.
        </p>
      </div>
    </details>
  );
}
