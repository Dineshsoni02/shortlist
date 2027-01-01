"""Lists the candidate "unrelated" pairs for an agent to read, and turns its answer into data.

    python ml/unrelated.py list FOLDER     writes part-a.txt and part-b.txt
    python ml/unrelated.py save FOLDER     reads related-a.json and related-b.json

See docs/TRAINING-2.md. Passages are named "<job>.<requirement>.<passage>", counted from 0."""

import json
import random
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "evals/data/ranking/train"
FROM_OTHER_JOBS = 12


def read() -> dict[str, list[dict[str, Any]]]:
    jobs: dict[str, list[dict[str, Any]]] = {}
    for file in sorted(TRAIN.glob("?.jsonl")):
        for line in file.read_text().splitlines():
            row = json.loads(line)
            jobs.setdefault(row["job"], []).append(row)
    return jobs


def candidates() -> dict[str, list[str]]:
    """Per requirement: all passages of the job's other requirements, and 12 from other jobs."""
    jobs, rng = read(), random.Random(0)
    everything = [
        f"{job}.{r}.{p}"
        for job, rows in jobs.items()
        for r, row in enumerate(rows)
        for p in range(len(row["passages"]))
    ]
    out = {}
    for job, rows in jobs.items():
        for r in range(len(rows)):
            own = [n for n in everything if n.startswith(f"{job}.")]
            near = [n for n in own if not n.startswith(f"{job}.{r}.")]
            far = rng.sample(
                [n for n in everything if not n.startswith(f"{job}.")], FROM_OTHER_JOBS
            )
            out[f"{job}.{r}"] = near + far
    return out


def main() -> None:
    what, folder = sys.argv[1], Path(sys.argv[2])
    jobs, wanted = read(), candidates()

    def text(name: str) -> Any:
        job, r, p = name.split(".")
        return jobs[job][int(r)]["passages"][int(p)]["text"].replace("\n", " / ")

    if what == "list":
        for writer in "ab":
            out = []
            for job, rows in jobs.items():
                if not job.startswith(writer):
                    continue
                out.append(f"\n##### {job} {rows[0]['title']}\nPASSAGES OF THIS JOB")
                for r, row in enumerate(rows):
                    out += [
                        f"[{job}.{r}.{p}] {text(f'{job}.{r}.{p}')}"
                        for p in range(len(row["passages"]))
                    ]
                for r, row in enumerate(rows):
                    out.append(
                        f"\nREQUIREMENT {job}.{r}: {row['requirement']}\n"
                        f"Check all passages of this job except {job}.{r}.*, and these:"
                    )
                    out += [
                        f"[{n}] {text(n)}" for n in wanted[f"{job}.{r}"] if n.split(".")[0] != job
                    ]
            (folder / f"part-{writer}.txt").write_text("\n".join(out) + "\n")
        return
    related: dict[str, list[str]] = {}
    for writer in "ab":
        related |= json.loads((folder / f"related-{writer}.json").read_text())
    unknown = [n for key, names in related.items() for n in names if n not in wanted.get(key, [])]
    if unknown or related.keys() - wanted.keys():
        sys.exit(f"Names that were not on the list: {unknown[:5]}")
    kept = {k: [n for n in names if n not in related.get(k, [])] for k, names in wanted.items()}
    (TRAIN / "unrelated.json").write_text(json.dumps(kept, indent=0) + "\n")
    print(f"kept {sum(map(len, kept.values()))} of {sum(map(len, wanted.values()))} pairs")


if __name__ == "__main__":
    main()
