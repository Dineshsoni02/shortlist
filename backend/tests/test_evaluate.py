"""The results table again from the repository: the rows we did not train, and its layout.

The fine-tuned row is in test_evaluate_tuned.py, so that CI can run the two side by side.
"""

import json

from ml.data import load_set, read_resume
from ml.evaluate import (
    MODELS,
    PRETRAINED,
    RESULTS,
    Bm25,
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

SAVED = json.loads((RESULTS / "ranking-provisional.json").read_text())


def test_S_ML_05_the_untrained_rows_are_reproduced() -> None:
    test = load_set("provisional")
    plain = load(MODELS, PRETRAINED)
    parts = {name: read_resume(text, plain.pairs.count) for name, text in test.texts.items()}
    rows = [chance(test), *(measure(n, m, test, parts) for n, m in untrained(plain, parts))]
    tuned = {name for name, _ in models()}
    assert differences(numbers_of(rows), {k: v for k, v in SAVED.items() if k not in tuned}) == []


def test_S_ML_05_the_page_names_every_row_and_its_label_status() -> None:
    test = load_set("provisional")
    cheap = Bm25(list(test.texts.values()))
    names = [name for name in SAVED if name != "Random order"]
    text, numbers = report(test, timing=False, methods=[(name, cheap) for name in names])
    assert numbers.keys() == SAVED.keys()
    table = text[text.index("| Method | nDCG@10 | MRR") :].split("\n\n")[0]
    assert all(f"| {name} |" in table for name in SAVED)
    assert "PROVISIONAL: labelled by AI, not by people" in text
    assert "NOT MEASURED" in table or (RESULTS / "llm-ranker-provisional.json").exists()


def test_S_ML_05_the_published_page_shows_the_saved_numbers() -> None:
    page = (RESULTS / "ranking-provisional.md").read_text()
    card = (RESULTS.parents[1] / "docs/MODEL_CARD.md").read_text()
    for name, measures in SAVED.items():
        means = [f"{sum(measures[m]) / len(measures[m]):.3f} [" for m in METRICS]
        for text in (page, card):
            row = next(x for x in text.splitlines() if x.startswith(f"| {name} |"))
            assert all(mean in row for mean in means), (name, row)
