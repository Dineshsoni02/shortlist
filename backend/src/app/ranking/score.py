"""From scores per (requirement, passage) to a ranking. Plain arithmetic on stored scores, so a
changed weight never runs the model again. Nothing here removes anybody from the list."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

MUST, NICE = 2.0, 1.0  # starting weights; the recruiter can change each one
UNCLEAR = "unclear"
BANDS = ("not found", "weak", "partial", "strong")


@dataclass(frozen=True)
class Requirement:
    id: str
    text: str
    must: bool
    weight: float


@dataclass(frozen=True)
class Scored:
    requirement: str
    kind: str
    start: int
    end: int
    score: float


@dataclass(frozen=True)
class Cuts:
    """Lowest score of the bands weak, partial and strong, per model. `weak` is None for a model
    whose low scores do not tell "absent" from "missed": then nothing is ever called not found."""

    weak: float | None
    partial: float
    strong: float

    def band(self, score: float) -> str:
        if self.weak is None and score < self.partial:
            return UNCLEAR
        limits = (self.weak or 0.0, self.partial, self.strong)
        return BANDS[sum(score >= cut for cut in limits)]

    @classmethod
    def load(cls, config: Path) -> "Cuts":
        return cls(**json.loads(config.read_text())["cuts"])


def best(scores: Iterable[Scored]) -> dict[str, Scored]:
    """The best passage per requirement: both its score and its evidence. First one on a tie."""
    out: dict[str, Scored] = {}
    for found in sorted(scores, key=lambda s: s.start):
        if found.requirement not in out or found.score > out[found.requirement].score:
            out[found.requirement] = found
    return out


def total(requirements: Sequence[Requirement], scores: Mapping[str, float]) -> float:
    """Weighted mean of the best score per requirement. No passage at all counts as 0."""
    weights = sum(r.weight for r in requirements)
    if not weights:
        return 0.0
    return sum(r.weight * scores.get(r.id, 0.0) for r in requirements) / weights


@dataclass(frozen=True)
class Finding:
    requirement: Requirement
    band: str
    verified: bool
    reason: str
    evidence: Scored | None


def explain(requirement: Requirement, found: Scored | None, cuts: Cuts) -> Finding:
    """Evidence is the passage that gave the score. Below the lowest band there is none to show:
    the best of several unrelated passages is still unrelated."""
    band = cuts.band(found.score) if found else BANDS[0]
    if found is None or band == BANDS[0]:
        return Finding(
            requirement,
            BANDS[0],
            False,
            "Not found: no part of the resume clearly shows this.",
            None,
        )
    if band == UNCLEAR:
        return Finding(
            requirement,
            band,
            False,
            "Not verified: no clear match. This is the closest text; read it to decide.",
            found,
        )
    if band == "weak":
        return Finding(
            requirement, band, False, "Not verified: only loosely related text was found.", found
        )
    return Finding(requirement, band, True, "The resume has text about this.", found)
