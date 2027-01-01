"""The fine-tuned row of the results table, again from the repository."""

import json

from ml.data import load_set, read_resume
from ml.evaluate import (
    MODELS,
    PRETRAINED,
    RESULTS,
    differences,
    measure,
    models,
    numbers_of,
    trained,
)

from app.ranking.engine import load


def test_S_ML_05_the_fine_tuned_row_is_reproduced() -> None:
    saved = json.loads((RESULTS / "ranking-provisional.json").read_text())
    test = load_set("provisional")
    count = load(MODELS, PRETRAINED).pairs.count
    parts = {name: read_resume(text, count) for name, text in test.texts.items()}
    rows = [measure(name, method, test, parts) for name, method in trained()]
    tuned = {name for name, _ in models()}
    assert tuned, "the repository holds a fine-tuned model"
    assert differences(numbers_of(rows), {k: v for k, v in saved.items() if k in tuned}) == []
