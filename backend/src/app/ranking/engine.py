"""Loads the chosen model once per process. Only the worker imports this: it needs PyTorch."""

import json
import threading
from collections.abc import Sequence
from functools import lru_cache
from pathlib import Path

from app.ranking.model import Scorer
from app.ranking.passages import passages
from app.ranking.score import Requirement, Scored

_one_at_a_time = threading.Lock()  # PyTorch already uses several cores for one resume


def load(models: Path, config: Path) -> Scorer:
    """`config` names the version and, for a fine-tuned model, the file with the changed layers."""
    about = json.loads(config.read_text())
    tuned = config.parent / about["weights"] if about.get("weights") else None
    return Scorer(models / "cross-encoder", tuned, about["version"])


@lru_cache(maxsize=1)
def scorer(models: Path, config: Path) -> Scorer:
    return load(models, config)


def score_resume(
    scorer: Scorer,
    text: str,
    sections: Sequence[tuple[str, int, int]],
    roles: Sequence[tuple[int, int]],
    requirements: Sequence[Requirement],
) -> list[Scored]:
    """Every requirement against every passage. One resume is always one call, so the same
    resume and the same list give the same numbers, whoever else is being scored."""
    parts = passages(text, sections, roles, scorer.pairs.count)
    pairs = [(r.text, p.text) for r in requirements for p in parts]
    with _one_at_a_time:
        found = scorer.score(pairs)
    keys = [(r.id, p) for r in requirements for p in parts]
    return [Scored(rid, p.kind, p.start, p.end, s) for (rid, p), s in zip(keys, found, strict=True)]
