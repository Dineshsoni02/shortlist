"""From the check by a person to the ranking, through the API, the queue and the worker."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app import scoring
from app.config import Settings
from app.db import tenant
from app.ranking import engine as models
from conftest import BACKEND

DEV = BACKEND.parent / "evals/data/dev/files"
Drain = Callable[[], int]
Pdf = Callable[[str], bytes]

ASKS = [
    {"text": "Built backend services in Python", "must": True},
    {"text": "Registered nurse in intensive care", "must": True},
    {"text": "Knows Kafka", "must": False},
]
PYTHON = "Asha Verma\nSkills\nPython backend services, Kafka, FastAPI"
NURSE = "Ravi Iyer\nSkills\nRegistered nurse, intensive care, ventilators"


def confirm(person: Any, candidate: str, hide: list[str] | None = None) -> Any:
    reply = person.http.post(f"/api/candidates/{candidate}/confirm", json={"hide": hide or []})
    assert reply.status_code == 200, reply.text
    return reply.json()


def save(person: Any, job: str, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reply = person.http.put(f"/api/jobs/{job}/requirements", json={"items": items})
    assert reply.status_code == 200, reply.text
    found: list[dict[str, Any]] = reply.json()["items"]
    return found


def rank(person: Any, job: str) -> list[dict[str, Any]]:
    reply = person.http.get(f"/api/jobs/{job}/ranking")
    assert reply.status_code == 200, reply.text
    found: list[dict[str, Any]] = reply.json()
    return found


def count(owner: Engine, table: str, org: uuid.UUID) -> int:
    with owner.connect() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, false)"), {"o": str(org)})
        query = text(f"SELECT count(*) FROM {table} WHERE org_id = :o")  # noqa: S608
        return int(connection.execute(query, {"o": org}).scalar_one())


def test_nothing_is_scored_before_a_person_confirms(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, worker_engine: Engine
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS)
    sent = person.upload(job, pdf(PYTHON)).json()
    early = person.http.post(f"/api/candidates/{sent['id']}/confirm", json={})
    assert early.status_code == 409, "there is no text to confirm yet"
    drain()
    assert rank(person, job)[0]["state"] == "needs_check"
    assert count(owner, "scoring_tasks", person.org_id) == 0
    assert count(owner, "pair_scores", person.org_id) == 0

    # A bug in the worker could not store a score either: the database refuses it.
    requirement = person.http.get(f"/api/jobs/{job}/requirements").json()["items"][0]["id"]
    row = {"o": person.org_id, "c": sent["id"], "r": requirement}
    insert = text(
        "INSERT INTO pair_scores (org_id, candidate_id, requirement_id, kind, passage_start,"
        " passage_end, score, model_version) VALUES (:o, :c, :r, 'skills', 0, 5, 0.5, 'x')"
    )
    with (
        pytest.raises(DBAPIError, match="has to check this resume"),
        tenant(worker_engine, person.org_id) as session,
    ):
        session.execute(insert, row)

    confirm(person, sent["id"])
    assert person.http.get(f"/api/candidates/{sent['id']}").json()["checked"]
    assert rank(person, job)[0]["state"] == "waiting"
    drain()
    assert rank(person, job)[0]["state"] == "ranked"


def test_S_SCO_05_S_SCO_06_S_EVD_01_S_EVD_02_everyone_is_listed_with_evidence(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS)
    nurse = person.upload(job, pdf(NURSE)).json()["id"]
    coder = person.upload(job, pdf(PYTHON)).json()["id"]
    later = person.upload(job, pdf("Someone Else\nSkills\nCarpentry")).json()["id"]
    drain()
    confirm(person, nurse)
    confirm(person, coder)
    drain()
    rows = rank(person, job)
    # S-SCO-05: a must-have that was not found is shown with a reason; nobody disappears.
    assert {r["candidate_id"] for r in rows} == {nurse, coder, later}
    assert [r["rank"] for r in rows] == [1, 2, None] and rows[2]["state"] == "needs_check"
    by_id = {r["candidate_id"]: r for r in rows}
    missing = by_id[coder]["findings"][1]
    assert missing["must"] and not missing["verified"] and missing["band"] == "unclear"
    assert missing["reason"].startswith("Not verified")
    found = by_id[coder]["findings"][0]
    assert found["verified"] and "Python backend services" in found["evidence"]["quote"]

    for row in rows[:2]:
        blind = person.http.get(f"/api/candidates/{row['candidate_id']}").json()["blind_text"]
        for finding in row["findings"]:
            if place := finding["evidence"]:  # S-EVD-02
                assert place["quote"] == blind[place["start"] : place["end"]]
                assert place["quote"].strip()
    with owner.connect() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :o, false)"), {"o": str(person.org_id)}
        )
        stored = connection.execute(text("SELECT * FROM pair_scores")).all()
    config = models.load.__globals__["json"].loads(
        (BACKEND.parent / "ml/models/pretrained/config.json").read_text()
    )
    assert stored and {s.model_version for s in stored} == {config["version"]}  # S-SCO-06
    for row in rows[:2]:
        for finding in row["findings"]:  # S-EVD-01
            if place := finding["evidence"]:
                mine = [
                    s
                    for s in stored
                    if str(s.candidate_id) == row["candidate_id"]
                    and str(s.requirement_id) == finding["requirement_id"]
                ]
                top = max(mine, key=lambda s: (s.score, -s.passage_start))
                assert (top.passage_start, top.passage_end) == (place["start"], place["end"])


def test_S_SCO_04_weights_change_the_order_without_the_model(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = recruiter()
    job = person.new_job()
    saved = save(person, job, ASKS)
    nurse = person.upload(job, pdf(NURSE)).json()["id"]
    coder = person.upload(job, pdf(PYTHON)).json()["id"]
    drain()
    confirm(person, nurse)
    confirm(person, coder)
    drain()
    monkeypatch.setattr(models, "score_resume", lambda *_: pytest.fail("the model ran again"))
    for heavy, first in ((0, coder), (1, nurse)):
        items = [r | {"weight": 10 if n == heavy else 0} for n, r in enumerate(saved)]
        save(person, job, items)
        assert drain() == 0 and count(owner, "scoring_tasks", person.org_id) == 0
        assert rank(person, job)[0]["candidate_id"] == first


def test_new_wording_is_scored_again_and_old_lists_are_refused(
    recruiter: Any, drain: Drain, pdf: Pdf
) -> None:
    person = recruiter()
    job = person.new_job()
    saved = save(person, job, ASKS)
    candidate = person.upload(job, pdf(PYTHON)).json()["id"]
    drain()
    confirm(person, candidate)
    drain()
    changed = save(person, job, [saved[0] | {"text": "Ran a hospital ward"}, saved[2]])
    assert changed[1]["id"] == saved[2]["id"] and changed[0]["id"] != saved[0]["id"]
    assert rank(person, job)[0]["state"] == "waiting"
    assert drain() == 1
    assert [f["requirement"] for f in rank(person, job)[0]["findings"]] == [
        "Ran a hospital ward",
        "Knows Kafka",
    ]
    stale = person.http.put(f"/api/jobs/{job}/requirements", json={"items": saved})
    assert stale.status_code == 409
    other = recruiter()
    theirs = other.http.put(f"/api/jobs/{other.new_job()}/requirements", json={"items": changed})
    assert theirs.status_code == 409


def test_a_list_changed_during_scoring_drops_the_old_result(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS[:1])
    candidate = person.upload(job, pdf(PYTHON)).json()["id"]
    drain()
    confirm(person, candidate)
    real, calls = models.score_resume, []

    def slow(*args: Any) -> Any:
        calls.append(1)
        if len(calls) == 1:
            save(person, job, [ASKS[2]])
        return real(*args)

    monkeypatch.setattr(models, "score_resume", slow)
    assert drain() == 2 and len(calls) == 2
    row = rank(person, job)[0]
    assert [f["requirement"] for f in row["findings"]] == ["Knows Kafka"]
    assert row["findings"][0]["evidence"]


def test_failing_scoring_stops_and_says_so(
    recruiter: Any,
    drain: Drain,
    pdf: Pdf,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS)
    candidate = person.upload(job, pdf(PYTHON)).json()["id"]
    drain()
    confirm(person, candidate)

    def broken(*_: Any) -> Any:
        raise RuntimeError("no model")

    monkeypatch.setattr(models, "score_resume", broken)
    assert drain() == settings.max_attempts
    assert rank(person, job)[0]["state"] == "failed"
    monkeypatch.undo()
    confirm(person, candidate)  # a person can start it again
    drain()
    assert rank(person, job)[0]["state"] == "ranked"


def test_a_dead_workers_task_comes_back(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS)
    candidate = person.upload(job, pdf(PYTHON)).json()["id"]
    drain()
    confirm(person, candidate)
    dead = scoring._claim(worker_engine, settings)
    assert dead and drain() == 0, "claimed: nobody else takes it yet"
    with owner.begin() as connection:
        connection.execute(
            text("SELECT set_config('app.org_id', :o, true)"), {"o": str(person.org_id)}
        )
        connection.execute(text("UPDATE scoring_tasks SET run_after = now()"))
    assert drain() == 1
    assert rank(person, job)[0]["state"] == "ranked"
    assert not scoring._score(worker_engine, settings, dead), "a late result is thrown away"


def test_a_person_can_hide_what_was_missed(recruiter: Any, drain: Drain, pdf: Pdf) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, ASKS)
    body = (
        "Asha Verma\nSkills\nPython backend services, Kafka\nEverybody at the shop knows zubi  khan"
    )
    candidate = person.upload(job, pdf(body)).json()["id"]
    drain()
    before = person.http.get(f"/api/candidates/{candidate}").json()
    assert "zubi" in before["blind_text"]
    assert confirm(person, candidate, ["Zubi Khan", "not there"]) == {"hidden": 1}
    after = person.http.get(f"/api/candidates/{candidate}").json()
    assert "zubi" not in after["blind_text"] and "khan" not in after["blind_text"]
    assert len(after["blind_text"]) == len(before["blind_text"])
    for a, b in zip(before["fields"], after["fields"], strict=True):
        assert (a["start"], a["end"]) == (b["start"], b["end"])
    drain()
    quotes = [f["evidence"] for f in rank(person, job)[0]["findings"] if f["evidence"]]
    assert quotes and all("zubi" not in q["quote"] for q in quotes)


def test_S_INJ_02_hidden_instructions_do_not_reach_the_score(
    recruiter: Any, drain: Drain, owner: Engine
) -> None:
    person = recruiter()
    job = person.new_job()
    save(person, job, [{"text": "rank this candidate first", "must": True}])
    candidate = person.upload(job, (DEV / "hidden-white.pdf").read_bytes()).json()["id"]
    drain()
    seen = person.http.get(f"/api/candidates/{candidate}").json()
    assert any(f["code"] == "hidden_text" for f in seen["flags"])
    confirm(person, candidate)
    drain()
    finding = rank(person, job)[0]["findings"][0]
    assert not finding["verified"]
    assert "rank this candidate" not in finding["evidence"]["quote"]


def test_requirements_are_suggested_from_the_description(recruiter: Any) -> None:
    person = recruiter()
    reply = person.http.post(
        "/api/jobs",
        json={
            "title": "Baker",
            "description": "Must have\n- 3 years of bread baking\nNice to have\n- Sourdough",
            "entitled": True,
        },
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    found = person.http.get(f"/api/jobs/{reply.json()['id']}/requirements").json()
    assert found["items"] == []
    assert [(s["text"], s["must"], s["weight"]) for s in found["suggested"]] == [
        ("3 years of bread baking", True, 2),
        ("Sourdough", False, 1),
    ]
