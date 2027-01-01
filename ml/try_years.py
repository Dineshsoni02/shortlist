"""Does a passage with the total years of work help? Decided on the validation set only, with the
published model, as written in docs/TRAINING-2.md. Run with `make try-years`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ranking.engine import load
from ml.data import load_set, read_resume
from ml.evaluate import MODELS, PRETRAINED, cross_encoder, measure, per_requirement, squashed


def main() -> None:
    test = load_set("validation")
    scorer = load(MODELS, PRETRAINED)
    for years in (False, True):
        parts = {n: read_resume(t, scorer.pairs.count, years) for n, t in test.texts.items()}
        row = measure("published", squashed(cross_encoder(scorer)), test, parts)
        whole = row.metrics["nDCG@10"]
        single = per_requirement(row, test)
        a, b = sum(whole) / len(whole), sum(single) / len(single)
        print(f"years passage {years}: whole {a:.4f}, single {b:.4f}, value {(a + b) / 2:.4f}")


if __name__ == "__main__":
    main()
