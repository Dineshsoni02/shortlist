"""The results table again from the repository, and the speed. About a minute or two in all."""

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

# Chosen in docs/DECISIONS.md, "Speed".
ONE_RESUME_SECONDS = 1.0
HUNDRED_RESUMES_SECONDS = 60.0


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


def test_S_ML_07_speed_is_within_the_budget(shipped: Scorer, test_set: RankingSet) -> None:
    asks = [r.text for r in test_set.jobs[0].requirements]
    parts = [[p.text for p in read_resume(t, shipped.pairs.count)] for t in test_set.texts.values()]
    method = squashed(cross_encoder(shipped))
    method(asks, parts[0])
    single = []
    for one in parts[:9]:
        started = time.perf_counter()
        method(asks, one)
        single.append(time.perf_counter() - started)
    started = time.perf_counter()
    for one in (parts * 2)[:100]:
        method(asks, one)
    hundred = time.perf_counter() - started
    print(f"one: {sorted(single)[4] * 1000:.0f} ms, a hundred: {hundred:.1f} s")
    assert sorted(single)[4] <= ONE_RESUME_SECONDS
    assert hundred <= HUNDRED_RESUMES_SECONDS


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
