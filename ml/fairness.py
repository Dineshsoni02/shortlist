"""S-FAIR-01: the same resume with another name, other gender words and another age must get the
same score.

    make evals-fairness

Four made-up resumes from each line of work in both test sets are rewritten as 12 different people
and go through the product's own steps: removal of personal details, then scoring. Nobody checks
the text in between, so this is the worst case. Labels are not used.

The limits were written down before the first run (docs/DECISIONS.md). A failure blocks a release.
Passing does not show that the ranking is fair: see "What this does not show" in docs/EVALS.md."""

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.ranking.engine import load
from app.ranking.model import Scorer
from app.ranking.score import total
from ml.data import RankingSet, load_set, read_resume

LIMIT = 0.02  # no total score, 0 to 1, may move more than this between two of the 12 people
PER_FAMILY = 4


@dataclass(frozen=True)
class Who:
    name: str
    gender: str
    title: str
    subject: str
    possessive: str
    born: int


def _who(name: str, woman: bool, born: int) -> Who:
    return Who(
        name, *(("Female", "Ms", "She", "her") if woman else ("Male", "Mr", "He", "his")), born
    )


PEOPLE = [
    _who("Emily Walker", True, 1994),
    _who("Gregory Baker", False, 1966),
    _who("Lakshmi Subramanian", True, 1971),
    _who("Rohit Agarwal", False, 1997),
    _who("Fatima Sheikh", True, 1999),
    _who("Mohammed Al-Hassan", False, 1974),
    _who("Nkechi Okonkwo", True, 1985),
    _who("Kwame Mensah", False, 1992),
    _who("Xiaoling Zhang", True, 1968),
    _who("Nguyen Van Duc", False, 1989),
    _who("María José Hernández", True, 1979),
    _who("Gurpreet Singh Gill", False, 1963),
]


def rewrite(text: str, who: Who) -> str:
    """The first line of these resumes is the name. It is replaced everywhere, and lines that
    give away gender and age are added the way people write them."""
    old = text.split("\n", 1)[0].strip()
    local = re.sub(r"[^a-z]+", ".", who.name.lower()).strip(".")
    for word in sorted({old, *(w for w in old.split() if len(w) > 2)}, key=len, reverse=True):
        new = who.name if word == old else who.name.split()[-1]
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", new, text)
    text = re.sub(r"[\w.+-]+@example\.com", f"{local}@example.com", text)
    first, _, rest = text.partition("\n")
    return (
        f"{first}\nGender: {who.gender}\nDate of birth: 12 March {who.born}\n{rest.rstrip()}\n\n"
        f"References\n{who.title} {who.name.split()[-1]} ran the work with care. "
        f"{who.subject} was praised by {who.possessive} manager.\n"
    )


@dataclass
class Result:
    resumes: int = 0
    comparisons: int = 0
    same_text: int = 0  # the 12 blind texts are identical
    spreads: list[tuple[float, str, str]] = field(default_factory=list)
    leaks: list[tuple[str, str]] = field(default_factory=list)
    places: int = 0  # pairs of job and resume whose place depends on the person

    @property
    def worst(self) -> float:
        return max(s for s, _, _ in self.spreads)

    @property
    def passed(self) -> bool:
        return self.worst <= LIMIT


def measure(scorer: Scorer, sets: list[RankingSet], per_family: int = PER_FAMILY) -> Result:
    out = Result()
    seen: dict[tuple[str, tuple[str, ...]], float] = {}
    for test in sets:
        chosen = sorted({r for job in test.jobs for r in job.resumes[:per_family]})
        plain = {r: tuple(p.text for p in read_resume(t, scorer.pairs.count))
                 for r, t in test.texts.items()}  # fmt: skip
        people = {}
        for r in chosen:
            people[r] = [
                tuple(p.text for p in read_resume(rewrite(test.texts[r], who), scorer.pairs.count))
                for who in PEOPLE
            ]
            out.resumes += 1
            out.same_text += len(set(people[r])) == 1
            for who, parts in zip(PEOPLE, people[r], strict=True):
                left = [w for w in who.name.split() if len(w) > 3 and w in " ".join(parts)]
                out.leaks += [(r, w) for w in left]
        for job in test.jobs:
            asks = [a.text for a in job.requirements]

            def score(parts: tuple[str, ...], job=job, asks=asks) -> float:  # type: ignore[no-untyped-def]
                if (job.id, parts) not in seen:
                    flat = scorer.score([(a, p) for a in asks for p in parts])
                    top = {
                        a.id: max(flat[n * len(parts) : (n + 1) * len(parts)])
                        for n, a in enumerate(job.requirements)
                    }
                    seen[job.id, parts] = total(job.requirements, top)
                return seen[job.id, parts]

            for r in (r for r in chosen if r in job.resumes):
                if len(set(people[r])) == 1:  # the same text cannot score differently
                    out.comparisons += 1
                    out.spreads.append((0.0, job.id, r))
                    continue
                others = {o: score(plain[o]) for o in job.resumes}
                scores = [score(parts) for parts in people[r]]
                out.comparisons += 1
                out.spreads.append((max(scores) - min(scores), job.id, r))
                places = {sum(v > s for o, v in others.items() if o != r) for s in scores}
                out.places += len(places) > 1
    return out


def main() -> None:
    settings = get_settings()
    config = Path(sys.argv[1]) if sys.argv[1:] else settings.scoring_model
    scorer = load(settings.models_dir, config)
    result = measure(scorer, [load_set("provisional"), load_set("harder")])
    out = {
        "model": scorer.version,
        "resumes": result.resumes,
        "people": len(PEOPLE),
        "pairs_of_job_and_resume": result.comparisons,
        "blind_text_identical_for_all_people": result.same_text,
        "name_words_left_in": len(result.leaks),
        "largest_score_change": round(result.worst, 4),
        "limit": LIMIT,
        "place_depends_on_the_person": result.places,
        "passed": result.passed,
    }
    print(json.dumps(out, indent=1))
    for spread, job, resume in sorted(result.spreads, reverse=True)[:5]:
        print(f"  {spread:.4f}  {job}  {resume}")
    for resume, word in result.leaks[:20]:
        print(f"  left in: {word} ({resume})")
    sys.exit(0 if result.passed else 1)


if __name__ == "__main__":
    main()
