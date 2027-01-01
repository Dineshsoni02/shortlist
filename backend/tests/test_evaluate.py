"""The results tables again from the repository: the rows we did not train.

The trained rows are in test_evaluate_tuned.py. Both take minutes, so CI runs them only when a file
that can change the ranking has changed. The layout is checked every time: test_evaluate_page.py."""

import json

import pytest
from ml.data import load_set, read_resume
from ml.evaluate import (
    MODELS,
    PRETRAINED,
    RESULTS,
    SETS,
    Numbers,
    chance,
    differences,
    measure,
    models,
    numbers_of,
    untrained,
)

from app.ranking.engine import load


def saved(name: str) -> Numbers:
    found: Numbers = json.loads((RESULTS / f"ranking-{name}.json").read_text())
    return found


@pytest.mark.parametrize("name", SETS)
def test_S_ML_05_the_untrained_rows_are_reproduced(name: str) -> None:
    test = load_set(name)
    plain = load(MODELS, PRETRAINED)
    parts = {r: read_resume(text, plain.pairs.count) for r, text in test.texts.items()}
    rows = [chance(test), *(measure(n, m, test, parts) for n, m in untrained(plain, parts))]
    tuned = {n for n, _ in models()}
    wanted = {n: v for n, v in saved(name).items() if n not in tuned}
    assert differences(numbers_of(rows), wanted) == []
