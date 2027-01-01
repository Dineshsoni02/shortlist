"""The ranking measures and their uncertainty. Small enough to check by hand (tests/test_ml.py)."""

import math
from collections.abc import Callable, Sequence

import numpy as np

RELEVANT = 2  # overall grades 2 and 3, "worth a call" and better


def dcg(grades: Sequence[int]) -> float:
    return sum((2**g - 1) / math.log2(place + 2) for place, g in enumerate(grades))


def ndcg(grades: Sequence[int], k: int = 10) -> float:
    """1 is the best possible order. `grades` are the true grades in the model's order."""
    ideal = dcg(sorted(grades, reverse=True)[:k])
    return dcg(grades[:k]) / ideal if ideal else 0.0


def reciprocal_rank(grades: Sequence[int]) -> float:
    """1 if the first resume is relevant, 1/2 if the second is the first relevant one."""
    return next((1 / place for place, g in enumerate(grades, 1) if g >= RELEVANT), 0.0)


def recall(grades: Sequence[int], k: int = 10) -> float:
    """The share of the relevant resumes that are in the first k."""
    relevant = sum(g >= RELEVANT for g in grades)
    return sum(g >= RELEVANT for g in grades[:k]) / relevant if relevant else 0.0


METRICS: dict[str, Callable[[Sequence[int]], float]] = {
    "nDCG@10": ndcg,
    "MRR": reciprocal_rank,
    "Recall@10": recall,
}


def bootstrap(per_job: Sequence[float], seed: int = 0, draws: int = 10_000) -> tuple[float, float]:
    """95% interval of the mean. Jobs are drawn with replacement, because jobs are what would
    differ next time. With 15 jobs this interval is somewhat too narrow: see tests/test_ml.py."""
    values = np.asarray(per_job, dtype=float)
    picks = np.random.default_rng(seed).integers(0, len(values), size=(draws, len(values)))
    low, high = np.percentile(values[picks].mean(axis=1), [2.5, 97.5])
    return float(low), float(high)


def verdict(a: tuple[float, float], b: tuple[float, float]) -> str:
    """The only wording used for comparing two intervals."""
    if a[0] > b[1]:
        return "better"
    return "worse" if a[1] < b[0] else "no clear difference"


def weighted_kappa(a: Sequence[int], b: Sequence[int], grades: int = 4) -> float:
    """Agreement beyond chance; a miss by two grades counts four times as much as by one."""
    seen = np.zeros((grades, grades))
    for x, y in zip(a, b, strict=True):
        seen[x, y] += 1
    chance = np.outer(seen.sum(1), seen.sum(0)) / seen.sum()
    weight = np.subtract.outer(np.arange(grades), np.arange(grades)) ** 2
    expected = (weight * chance).sum()
    return float(1 - (weight * seen).sum() / expected) if expected else 1.0
