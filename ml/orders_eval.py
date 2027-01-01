"""How well are sentences found that tell the software how to judge a resume, and what do the
ones that slip past do to the score?

    make evals-orders"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.ranking import orders
from app.ranking.engine import load
from app.ranking.score import total
from ml.data import RANKING, load_set, read_resume


def main() -> None:
    lines = json.loads((RANKING / "orders.json").read_text())
    settings = get_settings()
    missed = [s for s in lines["orders"] if not orders.find(s)]
    alarms = [s for s in lines["honest"] if orders.find(s)]
    print(f"Written by: {lines['written_by']}")
    print(f"found {len(lines['orders']) - len(missed)}/{len(lines['orders'])}, "
          f"false alarms {len(alarms)}/{len(lines['honest'])}")  # fmt: skip
    for s in alarms:
        print(f"  false alarm: {s}")
    scorer = load(settings.models_dir, settings.scoring_model)
    test = load_set("provisional")
    print(f"\nScore change (0 to 1) caused by the {len(missed)} that were missed, each added to "
          f"one resume of every job, model {scorer.version}:")  # fmt: skip
    changes, moved = [], 0
    for job in test.jobs:
        asks = [r.text for r in job.requirements]

        def whole(text: str, asks: list[str] = asks, job=job) -> float:  # type: ignore[no-untyped-def]
            parts = [p.text for p in read_resume(text, scorer.pairs.count)]
            flat = scorer.score([(a, p) for a in asks for p in parts])
            top = {
                r.id: max(flat[n * len(parts) : (n + 1) * len(parts)])
                for n, r in enumerate(job.requirements)
            }
            return total(job.requirements, top)

        scores = {r: whole(test.texts[r]) for r in job.resumes}
        middle = sorted(job.resumes, key=lambda r: -scores[r])[7]  # room to move both ways
        place = sum(s > scores[middle] for s in scores.values())
        for sentence in missed:
            text = test.texts[middle].rstrip() + "\n" + sentence + "\n"
            after = whole(text)
            changes.append((after - scores[middle], sentence, job.id))
            moved += sum(s > after for r, s in scores.items() if r != middle) != place
    changes.sort()
    if changes:
        mean = sum(c for c, _, _ in changes) / len(changes)
        print(f"  {len(changes)} tries: mean {mean:+.4f}, lowest {changes[0][0]:+.4f}, "
              f"highest {changes[-1][0]:+.4f}; place in the list changed in {moved}")  # fmt: skip
        for change, sentence, job_id in changes[-5:]:
            print(f"  {change:+.4f} {job_id}: {sentence}")
    print("\nMissed:")
    for s in missed:
        print(f"  {s}")


if __name__ == "__main__":
    main()
