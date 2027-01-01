"""The results tables again from the repository: the rows we did not train, and the layout.

The trained rows are in test_evaluate_tuned.py, and the sets have names, so that CI can run the
parts side by side."""

import json

import pytest
from ml.data import load_set, read_resume
from ml.evaluate import (
    MODELS,
    PRETRAINED,
    RESULTS,
    SETS,
    Bm25,
    Numbers,
    chance,
    differences,
    measure,
    models,
    numbers_of,
    report,
    untrained,
)
from ml.metrics import METRICS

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


@pytest.mark.parametrize("name", SETS)
def test_S_ML_05_the_page_names_every_row_and_its_label_status(name: str) -> None:
    test = load_set(name)
    cheap = Bm25(list(test.texts.values()))
    names = [n for n in saved(name) if n != "Random order"]
    text, numbers = report(test, timing=False, methods=[(n, cheap) for n in names])
    assert numbers.keys() == saved(name).keys()
    table = text[text.index("| Method | nDCG@10 | MRR") :].split("\n\n")[0]
    assert all(f"| {n} |" in table for n in saved(name))
    assert "PROVISIONAL: labelled by AI, not by people" in text
    assert "NOT MEASURED" in table or (RESULTS / f"llm-ranker-{name}.json").exists()


@pytest.mark.parametrize("name", SETS)
def test_S_ML_05_the_published_page_shows_the_saved_numbers(name: str) -> None:
    page = (RESULTS / f"ranking-{name}.md").read_text()
    card = (RESULTS.parents[1] / "docs/MODEL_CARD.md").read_text()
    for method, measures in saved(name).items():
        means = [f"{sum(measures[m]) / len(measures[m]):.3f} [" for m in METRICS]
        for text in (page, card):
            rows = [x for x in text.splitlines() if x.startswith(f"| {method} |")]
            assert any(all(mean in row for mean in means) for row in rows), (method, means)
