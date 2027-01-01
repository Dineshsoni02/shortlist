"""From scores per (requirement, passage) to a ranking. Plain arithmetic on stored scores, so a
changed weight never runs the model again. Nothing here removes anybody from the list."""

import json
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

MUST, NICE = 2.0, 1.0  # starting weights; the recruiter can change each one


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
    """Where the fitted bands of a model begin. The product uses only `partial`: from there on it
    says that it found text. The finer bands did not hold up (docs/MODEL_CARD.md)."""

    weak: float | None
    partial: float
    strong: float

    def found(self, score: float) -> bool:
        return score >= self.partial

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
    verified: bool
    reason: str
    evidence: Scored | None


def explain(requirement: Requirement, found: Scored | None, cuts: Cuts) -> Finding:
    """A low score does not mean that something is missing, so the closest text is always shown,
    and never called missing. Only a resume without any usable text has no evidence."""
    if found is None:
        reason = "Not verified: this resume has no text that could be compared."
        return Finding(requirement, False, reason, None)
    if cuts.found(found.score):
        return Finding(requirement, True, "Likely about this. Read it to be sure.", found)
    reason = "Not verified: no clear match. This is the closest text; read it to decide."
    return Finding(requirement, False, reason, found)
