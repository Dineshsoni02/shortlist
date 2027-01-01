"""Measures, the split, the labelling tool, and the frozen test set."""

import json
import re
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from ml.data import RANKING, VALIDATION, load_set, load_training, load_unrelated
from ml.label import SECOND, Book, handler
from ml.llm_ranker import HARD_CAP, Budget, OverCap, Reply, run
from ml.metrics import bootstrap, ndcg, recall, reciprocal_rank, verdict, weighted_kappa


def test_S_ML_01_no_job_in_two_splits() -> None:
    train, validation = load_training()
    test = load_set("provisional")
    splits = {
        "train": {g.job for g in train},
        "validation": {g.job for g in validation},
        "test": {j.id for j in test.jobs},
    }
    assert [len(s) for s in splits.values()] == [24, 8, 15]
    assert splits["validation"] == VALIDATION
    assert not splits["train"] & splits["validation"]
    assert not splits["test"] & (splits["train"] | splits["validation"])
    # Not the same job under another number, and no sentence carried over.
    asked = {r.text.lower() for j in test.jobs for r in j.requirements}
    trained = [*train, *validation]
    assert not asked & {g.requirement.lower() for g in trained}
    assert not {j.title.lower() for j in test.jobs} & {g.title.lower() for g in trained}

    def runs(text: str) -> set[str]:
        words = re.findall(r"\w+", text.lower())
        return {" ".join(words[i : i + 10]) for i in range(len(words) - 9)}

    seen = set().union(*(runs(t) for g in trained for t in g.texts))
    assert not seen & set().union(*(runs(t) for t in test.texts.values()))


def test_S_ML_01_the_second_attempt_keeps_its_sets_apart() -> None:
    """Training, the new validation set and both test sets share no job, line of work,
    requirement or sentence. One closing phrase that many resumes use is allowed."""
    train, short = load_training()
    sets = {name: load_set(name) for name in ("validation", "provisional", "harder")}
    stock = "the above information is true to the best of my knowledge"

    def runs(text: str) -> set[str]:
        words = re.findall(r"\w+", text.lower())
        found = {" ".join(words[i : i + 10]) for i in range(len(words) - 9)}
        return {f for f in found if f not in stock}

    titles = {"training": {g.title.lower() for g in [*train, *short]}}
    asks = {"training": {g.requirement.lower() for g in [*train, *short]}}
    texts = {"training": set().union(*(runs(t) for g in [*train, *short] for t in g.texts))}
    for name, found in sets.items():
        titles[name] = {j.title.lower() for j in found.jobs} | {j.family for j in found.jobs}
        asks[name] = {r.text.lower() for j in found.jobs for r in j.requirements}
        texts[name] = set().union(*(runs(t) for t in found.texts.values()))
    for part in (titles, asks, texts):
        for a, b in combinations(part, 2):
            assert not part[a] & part[b], (a, b)
    assert [len(s.jobs) for s in sets.values()] == [8, 15, 16]
    harder = sets["harder"]
    twice = sum(len(rows) for rows in harder.second.values())
    assert twice / sum(len(j.resumes) for j in harder.jobs) >= 0.2


def test_every_requirement_has_enough_unrelated_passages() -> None:
    found = load_unrelated()
    assert len(found) == 128 and min(len(v) for v in found.values()) >= 10


def test_S_ML_03_metrics_match_values_worked_out_by_hand() -> None:
    # Gains 2^g-1 are 7, 0, 3, 1; divided by log2(2), log2(3), log2(4), log2(5).
    order = [3, 0, 2, 1]
    dcg = 7 + 0 + 3 / 2 + 1 / 2.321928
    ideal = 7 + 3 / 1.584963 + 1 / 2
    assert ndcg(order) == pytest.approx(dcg / ideal, abs=1e-6)
    assert ndcg(order, k=2) == pytest.approx(7 / (7 + 3 / 1.584963), abs=1e-6)
    assert ndcg([3, 2, 1, 0]) == 1 and ndcg([0, 0]) == 0
    # Relevant means grade 2 or 3.
    assert reciprocal_rank([1, 0, 2, 3]) == pytest.approx(1 / 3)
    assert reciprocal_rank([3]) == 1 and reciprocal_rank([1, 1]) == 0
    assert recall([2, 0, 3, 1, 2], k=3) == pytest.approx(2 / 3)
    assert recall([0], k=10) == 0
    # Worked out by hand: one miss by one, chance expects (2*(1+18) + 2*(9+4)) / 4 = 16.
    assert weighted_kappa([0, 0, 1, 1], [0, 0, 1, 1]) == 1
    assert weighted_kappa([0, 1], [1, 0]) == -1
    assert weighted_kappa([0, 3, 0, 3], [0, 3, 1, 3]) == pytest.approx(1 - 1 / 16)


def test_S_ML_04_the_interval_covers_about_as_often_as_it_says() -> None:
    rng = np.random.default_rng(1)

    def covered(jobs: int) -> float:
        hits = 0
        for n in range(400):
            low, high = bootstrap(list(rng.normal(0.7, 0.1, jobs)), seed=n, draws=1000)
            hits += low <= 0.7 <= high
        return hits / 400

    assert 0.92 <= covered(60) <= 0.98
    # With 15 jobs the method is known to be a little too sure of itself.
    assert 0.88 <= covered(15) <= 0.97
    assert bootstrap([0.5] * 15) == (0.5, 0.5)


def test_better_is_only_said_when_intervals_do_not_overlap() -> None:
    assert verdict((0.8, 0.9), (0.6, 0.7)) == "better"
    assert verdict((0.6, 0.7), (0.8, 0.9)) == "worse"
    assert verdict((0.7, 0.9), (0.6, 0.7)) == "no clear difference"


def test_the_test_set_says_who_labelled_it() -> None:
    about = load_set("provisional").about
    assert about["status"] == "PROVISIONAL: labelled by AI, not by people"
    assert "not human agreement" in about["note"]
    for table in (RANKING.parent.parent / "results").glob("ranking-provisional*.md"):
        assert about["status"] in table.read_text()
    second = load_set("provisional").second
    assert set(second) == set(SECOND) and all(len(rows) == 15 for rows in second.values())
    assert sum(map(len, second.values())) >= 0.2 * 225


def test_unfinished_labels_by_people_are_refused() -> None:
    if list((RANKING / "human/labels").glob("*.json")):
        pytest.skip("people have labelled the set")
    with pytest.raises(SystemExit, match="not fully labelled"):
        load_set("human")


def test_the_labelling_tool_saves_resumes_and_shows_no_other_grades(tmp_path: Path) -> None:
    source, file = RANKING / "provisional", tmp_path / "labels/asha.json"
    book = Book(source, file, "asha", SECOND)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(book, 0))
    port = server.server_address[1]
    server.RequestHandlerClass = handler(book, port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"

    def call(path: str, body: Any = None, **headers: str) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(base + path, data, headers)  # noqa: S310
        try:
            with urllib.request.urlopen(request) as reply:  # noqa: S310
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    try:
        _, first = call("/next")
        assert (first["done"], first["all"], first["grades"]) == (0, 60, {})
        job, resume = first["job"]["id"], first["resume"]
        good = {"overall": 1} | {r["id"]: 2 for r in first["job"]["requirements"]}
        sent = {"job": job, "resume": resume, "grades": good}
        assert call("/save", sent | {"grades": good | {"overall": 4}})[0] == 422
        assert call("/save", sent | {"grades": {"overall": 1}})[0] == 422
        assert call("/save", sent | {"job": "backend-1"})[0] == 422
        assert call("/save", sent, Origin="http://evil.example")[0] == 403
        assert call("/next", Host="evil.example")[0] == 403
        assert not file.exists()
        status, following = call("/save", sent)
        assert status == 200 and following["done"] == 1 and following["resume"] != resume
        assert json.loads(file.read_text())["labels"] == {job: {resume: good}}
        assert Book(source, file, "asha", SECOND).next()["done"] == 1, "carries on after a stop"
        assert call(f"/next/{job}/{resume}")[1]["grades"] == good
    finally:
        server.shutdown()
        server.server_close()


def test_the_paid_ranker_cannot_pass_its_cap(tmp_path: Path) -> None:
    class Fake:
        calls = 0

        def ask(self, text: str) -> Reply:
            self.calls += 1
            return Reply(50, 3000, 1000)

    test = load_set("provisional")
    texts = dict.fromkeys(test.texts, "Skills")
    fake, kept = Fake(), tmp_path / "kept.json"
    budget = Budget(5, 25, cap=0.5)
    with pytest.raises(OverCap):
        run(test, texts, fake, budget, kept)
    assert budget.spent <= 0.5 and len(json.loads(kept.read_text())) == fake.calls
    before = fake.calls
    with pytest.raises(OverCap):  # a second run goes on, and has its own cap
        run(test, texts, fake, Budget(5, 25, cap=0.5), kept)
    assert len(json.loads(kept.read_text())) == fake.calls > before
    assert Budget(5, 25, cap=1000).cap == HARD_CAP
    with pytest.raises(ValueError, match="prices"):
        Budget(0, 25, cap=1)
