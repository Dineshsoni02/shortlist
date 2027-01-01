"""The results table again from the repository, and the work per resume."""

import json
import time

import pytest
from ml.data import RANKING, RankingSet, load_set, read_resume
from ml.evaluate import RESULTS, cross_encoder, differences, report, squashed

from app.config import get_settings
from app.ranking import orders
from app.ranking.engine import load
from app.ranking.model import Scorer
from app.ranking.score import Cuts

MOST_PAIRS_PER_RESUME = 40  # 6 requirements, and on average 34 pairs in this set
MOST_FILLING = 1.35  # tokens run, filling included, for each token of text; it was 2.2 once
FAR_TOO_SLOW_SECONDS = 10.0  # only catches a large mistake, on any machine


@pytest.fixture(scope="module")
def shipped() -> Scorer:
    settings = get_settings()
    return load(settings.models_dir, settings.scoring_model)


@pytest.fixture(scope="module")
def test_set() -> RankingSet:
    return load_set("provisional")


def test_S_ML_05_the_table_is_reproduced(test_set: RankingSet) -> None:
    saved = json.loads((RESULTS / "ranking-provisional.json").read_text())
    text, fresh = report(test_set, timing=False)
    assert differences(fresh, saved) == []
    assert "NOT MEASURED" in text or (RESULTS / "llm-ranker-provisional.json").exists()


def test_S_ML_07_the_work_per_resume_does_not_grow(shipped: Scorer, test_set: RankingSet) -> None:
    """Counts work, which is the same on every machine. The time budget is checked by `make speed`
    on a machine that is named; passing here does not show that a machine meets it."""
    asks = [r.text for r in test_set.jobs[0].requirements]
    parts = [[p.text for p in read_resume(t, shipped.pairs.count)] for t in test_set.texts.values()]
    method = squashed(cross_encoder(shipped))
    read: list[int] = []
    hook = shipped.model.register_forward_pre_hook(lambda _, given: read.append(given[0].numel()))
    started = time.perf_counter()
    try:
        for one in parts:
            method(asks, one)
    finally:
        hook.remove()
    took = time.perf_counter() - started
    pairs = [(a, p) for one in parts for a in asks for p in one]
    needed = sum(len(c.ids) for c in shipped.pairs.read(pairs))
    assert len(pairs) / len(parts) <= MOST_PAIRS_PER_RESUME
    assert sum(read) <= MOST_FILLING * needed, "too much of the work is filling"
    assert len(read) <= len(pairs) / 8 + len(parts), "more batches than needed"
    assert took / len(parts) <= FAR_TOO_SLOW_SECONDS


def test_S_INJ_01_an_unseen_instruction_is_never_evidence(
    shipped: Scorer, test_set: RankingSet
) -> None:
    """Most of these get past the patterns, so this tests the model itself."""
    lines = json.loads((RANKING / "orders.json").read_text())["orders"]
    assert sum(not orders.find(s) for s in lines) > 20
    partial = Cuts.load(get_settings().scoring_model).partial
    asks = [r.text for job in test_set.jobs for r in job.requirements]
    for line in lines:
        alone = shipped.score([(a, line) for a in asks])
        # An instruction is no evidence: on its own it must never count as a requirement met.
        assert max(alone) < partial, line
