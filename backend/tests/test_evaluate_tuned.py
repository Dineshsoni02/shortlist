"""The rows of our own models, again from the repository. The first attempt is out of use, so it is
run on the first set only."""

import json

import pytest
from ml.data import load_set, read_resume
from ml.evaluate import (
    MODELS,
    PRETRAINED,
    RESULTS,
    SETS,
    differences,
    measure,
    models,
    numbers_of,
    trained,
)

from app.config import get_settings
from app.ranking.engine import load


@pytest.mark.parametrize("name", SETS)
def test_S_ML_05_the_trained_rows_are_reproduced(name: str) -> None:
    saved = json.loads((RESULTS / f"ranking-{name}.json").read_text())
    test = load_set(name)
    count = load(MODELS, PRETRAINED).pairs.count
    parts = {r: read_resume(text, count) for r, text in test.texts.items()}
    chosen = trained()[SETS.index(name) :]
    rows = [measure(n, method, test, parts) for n, method in chosen]
    wanted = {n for n, _ in chosen}
    assert models()[-1][0] in wanted and models()[-1][1] == get_settings().scoring_model
    assert differences(numbers_of(rows), {k: v for k, v in saved.items() if k in wanted}) == []
