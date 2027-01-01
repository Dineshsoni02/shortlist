"""The published tables: layout, label status, and the same numbers in every place. And that CI
knows each file that can change them."""

import ast
import re
from pathlib import Path

import pytest
from ml.data import load_set
from ml.evaluate import RESULTS, SETS, Bm25, report
from ml.metrics import METRICS

from conftest import BACKEND
from test_evaluate import saved

ROOT = BACKEND.parent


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


def imported(file: Path, only: str | None = None) -> set[Path]:
    """Our own modules that a file uses; with `only`, those that this one function uses."""
    tree = ast.parse(file.read_text())
    used = None
    if only:
        [function] = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == only]
        used = {n.id for n in ast.walk(function) if isinstance(n, ast.Name)}
    out = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom) or not node.module:
            continue
        if (top := node.module.split(".")[0]) in ("app", "ml"):
            base = ROOT if top == "ml" else BACKEND / "src"
            for name in node.names:
                if used is None or (name.asname or name.name) in used:
                    path = base.joinpath(*node.module.split("."))
                    module = path / f"{name.name}.py"
                    out.add(module if module.exists() else path.with_suffix(".py"))
    return out


def test_ci_runs_the_slow_ranking_tests_when_a_file_they_use_changes() -> None:
    pipeline = BACKEND / "src/app/pipeline.py"
    todo = {ROOT / "ml/data.py", ROOT / "ml/evaluate.py", BACKEND / "src/app/config.py"}
    todo |= set(BACKEND.glob("tests/test_evaluate*.py")) - {Path(__file__)}
    seen: set[Path] = set()
    while todo:
        file = todo.pop()
        seen.add(file)
        # Of the whole pipeline the ranking uses one function, and never the language model in it.
        todo |= imported(file, "analyse" if file == pipeline else None) - seen
        todo.discard(BACKEND / "src/app/llm.py")
    assert {pipeline, BACKEND / "src/app/redact.py", BACKEND / "src/app/ranking/model.py"} <= seen
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    [call] = re.findall(r"hashFiles\((.*?)\)", workflow, re.S)
    listed = {f for pattern in re.findall(r"'(.+?)'", call) for f in ROOT.glob(pattern)}
    assert {str(f.relative_to(ROOT)) for f in seen - listed} == set()
