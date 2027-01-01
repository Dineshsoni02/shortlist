"""The task queue, idempotency and the progress stream."""

import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from app import queue
from app.states import ALLOWED, Actor, NotAllowed, Status, check
from conftest import BACKEND, NewRecruiter, Recruiter

Pdf = Callable[[str], bytes]
Drain = Callable[[], int]


def read_events(user: Recruiter, job: str, until: Callable[[list[dict[str, str]]], bool],
                last_id: str | None = None) -> list[dict[str, str]]:  # fmt: skip
    events: list[dict[str, str]] = []
    headers = {"Last-Event-ID": last_id} if last_id else {}
    with user.http.stream("GET", f"/api/jobs/{job}/events", headers=headers) as stream:
        current: dict[str, str] = {}
        for line in stream.iter_lines():
            if line.startswith(("id:", "event:", "data:")):
                name, value = line.split(":", 1)
                current[name] = value.strip()
            elif not line and "data" in current:
                events.append(current)
                current = {}
                if until(events):
                    break
    return events


def test_state_machine_allows_only_the_listed_moves() -> None:
    for current in Status:
        for to in Status:
            for actor in Actor:
                if actor in ALLOWED.get((current, to), ()):
                    check(current, to, actor)
                else:
                    with pytest.raises(NotAllowed):
                        check(current, to, actor)


def test_X_IDM_01_same_create_twice_makes_one_job(recruiter: NewRecruiter) -> None:
    user = recruiter()
    body = {"title": "Once", "entitled": True}
    key = {"Idempotency-Key": uuid.uuid4().hex}
    with ThreadPoolExecutor(8) as pool:
        replies = list(
            pool.map(lambda _: user.http.post("/api/jobs", json=body, headers=key), range(8))
        )
    assert {r.status_code for r in replies} == {201}
    assert len({r.text for r in replies}) == 1
    assert len(user.http.get("/api/jobs").json()["items"]) == 1
    changed = user.http.post("/api/jobs", json=body | {"title": "Other"}, headers=key)
    assert changed.status_code == 422


def test_X_IDM_01_same_upload_twice_has_one_effect(
    recruiter: NewRecruiter, pdf: Pdf, owner: Engine
) -> None:
    user = recruiter()
    job, data, key = user.new_job(), pdf("idempotent"), uuid.uuid4().hex
    with ThreadPoolExecutor(6) as pool:
        replies = list(pool.map(lambda _: user.upload(job, data, "a.pdf", key), range(6)))
    assert {r.status_code for r in replies} == {201}
    assert len({r.text for r in replies}) == 1
    assert len(user.resumes(job)) == 1


def test_S_JOB_03_same_batch_submitted_twice_is_one_batch(
    recruiter: NewRecruiter, pdf: Pdf, drain: Drain, owner: Engine
) -> None:
    user = recruiter()
    job = user.new_job()
    batch = [pdf(f"batch {n}") for n in range(5)]
    with ThreadPoolExecutor(10) as pool:  # both submissions at once, with fresh keys
        replies = list(pool.map(lambda d: user.upload(job, d), batch + batch))
    assert {r.status_code for r in replies} == {201}
    assert len(user.resumes(job)) == 5
    assert drain() == 5
    with owner.connect() as connection:
        attempts = connection.scalar(
            text("SELECT sum(attempts) FROM processing_jobs WHERE org_id = :o"),
            {"o": user.org_id},
        )
    assert attempts == 5


def test_two_workers_never_take_the_same_task(
    recruiter: NewRecruiter, pdf: Pdf, worker_engine: Engine
) -> None:
    user = recruiter()
    job = user.new_job()
    for n in range(12):
        user.upload(job, pdf(f"claim {n}"))
    with ThreadPoolExecutor(6) as pool:
        claims = list(pool.map(lambda n: queue.claim(worker_engine, f"w{n}", 60), range(18)))
    taken = [c.task_id for c in claims if c]
    assert len(taken) == len(set(taken)) == 12


def test_a_worker_that_lost_its_lease_cannot_write(
    recruiter: NewRecruiter, pdf: Pdf, worker_engine: Engine
) -> None:
    user = recruiter()
    job = user.new_job()
    user.upload(job, pdf("zombie"))
    first = queue.claim(worker_engine, "slow", 0.05)
    assert first
    time.sleep(0.1)
    assert queue.sweep(worker_engine) == 1
    second = queue.claim(worker_engine, "fresh", 60)
    assert second and second.attempt == 2
    with pytest.raises(queue.LeaseLost):
        queue.progress(worker_engine, first, "parsing", 50)
    queue.progress(worker_engine, second, "parsing", 50)


def test_a_task_that_keeps_killing_workers_is_given_up(
    recruiter: NewRecruiter, pdf: Pdf, worker_engine: Engine
) -> None:
    user = recruiter()
    job = user.new_job()
    user.upload(job, pdf("poison"))
    for _ in range(3):
        assert queue.claim(worker_engine, "dies", 0.02)
        time.sleep(0.05)
        queue.sweep(worker_engine)
    assert queue.claim(worker_engine, "next", 1) is None
    (row,) = user.resumes(job)
    assert row["status"] == "failed" and "several times" in str(row["reason"])


def test_unexpected_error_is_retried_then_reported(
    recruiter: NewRecruiter, pdf: Pdf, drain: Drain, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import storage

    user = recruiter()
    job = user.new_job()
    user.upload(job, pdf("flaky"))
    real, calls = storage.load, []

    def flaky(key: uuid.UUID) -> bytes:
        calls.append(key)
        if len(calls) == 1:
            raise OSError("disk hiccup")
        return real(key)

    monkeypatch.setattr(storage, "load", flaky)
    assert drain() == 2
    assert user.resumes(job)[0]["status"] == "succeeded"


def test_S_JOB_02_killed_worker_batch_completes_without_redoing_finished_files(
    recruiter: NewRecruiter, pdf: Pdf, owner: Engine
) -> None:
    user = recruiter()
    job = user.new_job()
    total = 30
    for n in range(total):
        user.upload(job, pdf(f"kill test {n}"))

    def start() -> subprocess.Popen[bytes]:
        env = os.environ | {"LEASE_SECONDS": "2", "WORKER_CONCURRENCY": "2"}
        return subprocess.Popen(
            [sys.executable, "-m", "app.worker"], env=env, cwd=BACKEND, stdout=subprocess.DEVNULL
        )

    def finished() -> dict[uuid.UUID, int]:
        with owner.connect() as connection:
            rows = connection.execute(
                text(
                    "SELECT id, attempts FROM processing_jobs "
                    "WHERE org_id = :o AND status = 'succeeded'"
                ),
                {"o": user.org_id},
            )
            return {row.id: row.attempts for row in rows}

    worker = start()
    try:
        deadline = time.monotonic() + 30
        while len(finished()) < 3 and time.monotonic() < deadline:
            time.sleep(0.005)
        worker.send_signal(signal.SIGKILL)
        worker.wait()
        before = finished()
        assert 3 <= len(before) < total, "the kill must land in the middle of the batch"

        worker = start()
        deadline = time.monotonic() + 90
        while len(finished()) < total and time.monotonic() < deadline:
            time.sleep(0.05)
        after = finished()
        assert len(after) == total
        assert {k: after[k] for k in before} == before, "finished files were processed again"

        worker.send_signal(signal.SIGTERM)  # and a polite stop exits cleanly
        assert worker.wait(15) == 0
    finally:
        worker.kill()


def test_progress_stream_resumes_without_loss_or_repeats(
    recruiter: NewRecruiter, pdf: Pdf, drain: Drain
) -> None:
    user = recruiter()
    job = user.new_job()
    for n in range(4):
        user.upload(job, pdf(f"stream {n}"))

    def done(events: list[dict[str, str]]) -> bool:
        return sum('"succeeded"' in e["data"] for e in events) == 4

    whole: list[dict[str, str]] = []
    reader = threading.Thread(target=lambda: whole.extend(read_events(user, job, done)))
    reader.start()
    drain()
    reader.join(20)
    ids = [int(e["id"]) for e in whole]
    assert ids == sorted(set(ids)) and len(ids) >= 12  # queued, reading, done for each

    first = read_events(user, job, lambda e: len(e) == 5)
    rest = read_events(user, job, lambda e: len(e) == len(whole) - 5, last_id=first[-1]["id"])
    assert first + rest == whole


def test_the_same_file_in_two_jobs_reports_progress_to_both(
    recruiter: NewRecruiter, pdf: Pdf, drain: Drain
) -> None:
    user = recruiter()
    one, two = user.new_job(), user.new_job()
    data = pdf("shared")
    user.upload(one, data)
    assert user.upload(two, data).json()["already_had"] is True
    assert drain() == 1
    for job in (one, two):
        assert user.resumes(job)[0]["status"] == "succeeded"
        assert (
            '"succeeded"' in read_events(user, job, lambda e: '"succ' in e[-1]["data"])[-1]["data"]
        )


def test_audit_log_is_append_only(app_engine: Engine, recruiter: NewRecruiter) -> None:
    user = recruiter()
    user.new_job()
    from app.db import tenant

    for statement in ("DELETE FROM audit_log", "UPDATE audit_log SET action = 'x'"):
        with (
            pytest.raises(DBAPIError, match="permission denied"),
            tenant(app_engine, user.org_id) as session,
        ):
            session.execute(text(statement))


def test_entitlement_is_required_and_recorded(recruiter: NewRecruiter, owner: Engine) -> None:
    user = recruiter()
    reply = user.http.post(
        "/api/jobs",
        json={"title": "x", "entitled": False},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    )
    assert reply.status_code == 422
    user.new_job()
    with owner.connect() as connection:
        n = connection.scalar(
            text("SELECT count(*) FROM consents WHERE org_id = :o"), {"o": user.org_id}
        )
    assert n == 1
