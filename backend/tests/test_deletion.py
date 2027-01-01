"""Deleted means gone: rows, files, text, scores, paused decisions, and after a restore too."""

import json
import logging
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import httpx
import pytest
from scripts.backup import backup, restore
from sqlalchemy import Engine, create_engine, text

from app import deletion, storage
from app.config import Settings
from app.db import tenant
from app.worker import Worker
from conftest import ORIGIN, TEST_DB, Server, admin_sql
from test_decisions import ask, saved_threads, threads_of
from test_scoring import ASKS, PYTHON, confirm, rank, save

Drain = Callable[[], int]
Pdf = Callable[[str], bytes]
SECRET = "Zubaida Qureshi"


def everything(owner: Engine, org: uuid.UUID) -> dict[str, int]:
    """Rows of this organisation in every table that has one, whatever its name."""
    with owner.connect() as connection:
        tables = (
            connection.execute(
                text(
                    "SELECT table_name FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND column_name = 'org_id'"
                )
            )
            .scalars()
            .all()
        )
        counts = {
            t: connection.execute(
                text(f"SELECT count(*) FROM {t} WHERE org_id = :o"),  # noqa: S608
                {"o": org},
            ).scalar_one()
            for t in tables
        }
    assert len(tables) >= 17
    return {t: n for t, n in counts.items() if n}


def files(owner: Engine, org: uuid.UUID) -> list[Path]:
    with owner.connect() as connection:
        keys = connection.execute(
            text("SELECT storage_key FROM resume_files WHERE org_id = :o"), {"o": org}
        ).scalars()
        return [storage._path(k) for k in keys]


def filled(person: Any, drain: Drain, pdf: Pdf) -> tuple[str, list[str]]:
    """A job with two scored resumes, each with a decision that waits for an answer."""
    job = person.new_job()
    save(person, job, ASKS)
    ids = [
        person.upload(job, pdf(f"{SECRET}\n{PYTHON}\n{uuid.uuid4()}"), f"{SECRET}.pdf").json()["id"]
        for _ in range(2)
    ]
    drain()
    for one in ids:
        confirm(person, one, ["Zubaida"])
    drain()
    for one in ids:
        assert ask(person, one, "on_hold").status_code == 201
    return job, ids


def test_X_PRV_01_deleting_a_candidate_leaves_nothing(
    recruiter: Any,
    drain: Drain,
    pdf: Pdf,
    owner: Engine,
    app_engine: Engine,
    worker_engine: Engine,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    person = recruiter()
    job, (gone, kept) = filled(person, drain, pdf)
    with tenant(app_engine, person.org_id) as session:
        file_of_gone = session.execute(
            text(
                "SELECT storage_key FROM resume_files f JOIN candidates c "
                "ON c.resume_file_id = f.id WHERE c.id = :c"
            ),
            {"c": gone},
        ).scalar_one()
    threads = threads_of(app_engine, person.org_id)
    assert saved_threads(owner, threads) > 0 and storage._path(file_of_gone).exists()
    before = everything(owner, person.org_id)

    assert person.http.delete(f"/api/candidates/{gone}").status_code == 204
    assert person.http.delete(f"/api/candidates/{gone}").status_code == 404
    assert person.http.get(f"/api/candidates/{gone}").status_code == 404
    while deletion.finish(worker_engine, settings):
        pass
    assert not storage._path(file_of_gone).exists()
    after = everything(owner, person.org_id)
    for table in ("candidates", "resume_files", "documents", "processing_jobs", "approvals"):
        assert (before[table], after[table]) == (2, 1), table
    for table in ("extracted_fields", "resume_sections", "pair_scores", "job_events"):
        assert after[table] < before[table], table
    assert len(threads_of(app_engine, person.org_id)) == 1
    alive = threads_of(app_engine, person.org_id)
    assert saved_threads(owner, [t for t in threads if t not in alive]) == 0
    assert [r["candidate_id"] for r in rank(person, job)] == [kept]

    # No row anywhere still names the candidate, except the log entries that it was there.
    with owner.connect() as connection:
        columns = connection.execute(
            text(
                "SELECT table_schema, table_name, column_name FROM information_schema.columns "
                "WHERE table_schema IN ('public', 'checkpoints')"
            )
        ).all()
        named = {
            t
            for s, t, c in columns
            if connection.execute(
                text(f'SELECT 1 FROM {s}."{t}" WHERE CAST("{c}" AS text) LIKE :i LIMIT 1'),  # noqa: S608
                {"i": f"%{gone}%"},
            ).first()
        }
    assert named == {"audit_log"}
    log = deletion.log_file(settings).read_text()
    assert gone in log and SECRET not in log
    for record in caplog.records:
        assert "Zubaida" not in str(record.__dict__)


def test_X_PRV_01_deleting_a_job_deletes_all_of_it(
    recruiter: Any,
    drain: Drain,
    pdf: Pdf,
    owner: Engine,
    app_engine: Engine,
    worker_engine: Engine,
    settings: Settings,
) -> None:
    person = recruiter()
    job, _ = filled(person, drain, pdf)
    threads, paths = threads_of(app_engine, person.org_id), files(owner, person.org_id)
    assert len(paths) == 2
    assert person.http.delete(f"/api/jobs/{job}").status_code == 204
    while deletion.finish(worker_engine, settings):
        pass
    assert set(everything(owner, person.org_id)) == {"users", "sessions", "audit_log"}
    assert saved_threads(owner, threads) == 0
    assert not any(p.exists() for p in paths)


def test_a_file_that_another_job_still_uses_stays(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings
) -> None:
    person = recruiter()
    first, second = person.new_job(), person.new_job("Other")
    data = pdf(PYTHON)
    person.upload(first, data)
    kept = person.upload(second, data).json()["id"]
    drain()
    [path] = files(owner, person.org_id)
    assert person.http.delete(f"/api/jobs/{first}").status_code == 204
    deletion.finish(worker_engine, settings)
    assert path.exists()
    assert "Python" in person.http.get(f"/api/candidates/{kept}").json()["blind_text"]


def test_no_embedding_is_ever_stored(owner: Engine) -> None:
    """Passages are scored in memory. If a vector column is added, deletion must cover it."""
    with owner.connect() as connection:
        found = connection.execute(
            text(
                "SELECT table_name, column_name FROM information_schema.columns "
                "WHERE table_schema IN ('public', 'checkpoints') "
                "AND udt_name IN ('vector', 'halfvec', 'sparsevec', '_float4', '_float8')"
            )
        ).all()
    assert found == []


def test_deleting_while_the_same_file_is_uploaded(
    recruiter: Any, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings
) -> None:
    person = recruiter()
    job = person.new_job()
    data = pdf(PYTHON)
    sent = person.upload(job, data).json()["id"]
    for _ in range(8):
        with ThreadPoolExecutor(2) as pool:
            removed = pool.submit(person.http.delete, f"/api/candidates/{sent}")
            added = pool.submit(person.upload, job, data)
        assert removed.result().status_code == 204
        assert added.result().status_code == 201, added.result().text
        rows = person.resumes(job)
        if not rows:  # the upload came first and was then deleted
            rows = [person.upload(job, data).json()]
        sent = str(rows[0]["id"])
        while deletion.finish(worker_engine, settings):
            pass
        assert all(p.exists() for p in files(owner, person.org_id))


def test_S_PRV_02_old_uploads_are_deleted_by_the_worker(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings
) -> None:
    person = recruiter()
    job, (old, new) = filled(person, drain, pdf)
    paths = files(owner, person.org_id)
    with owner.begin() as connection:
        connection.execute(
            text(
                "UPDATE candidates SET created_at = now() - make_interval(days => :d) WHERE id=:i"
            ),
            {"d": settings.retention_days + 1, "i": old},
        )
        connection.execute(
            text(
                "UPDATE candidates SET created_at = now() - make_interval(days => :d) WHERE id=:i"
            ),
            {"d": settings.retention_days - 1, "i": new},
        )
    worker = Worker(worker_engine, settings)
    worker.beat()  # the worker's ordinary heartbeat, nothing special
    worker.beat()
    assert [r["candidate_id"] for r in rank(person, job)] == [new]
    assert sum(p.exists() for p in paths) == 1


def demo(server: Server) -> httpx.Client:
    http = httpx.Client(base_url=server.url, headers={"Origin": ORIGIN}, timeout=20)
    reply = http.post("/api/demo")
    assert reply.status_code == 201, reply.text
    http.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
    return http


@pytest.fixture
def demo_server(owner: Engine, settings: Settings) -> Any:
    with Server(settings.model_copy(update={"demo_enabled": True})) as running:
        yield running
    with owner.begin() as connection:
        mine = "(SELECT id FROM orgs WHERE expires_at IS NOT NULL)"
        connection.execute(text(f"DELETE FROM jobs WHERE org_id IN {mine}"))  # noqa: S608
        connection.execute(text("DELETE FROM orgs WHERE expires_at IS NOT NULL"))


def org_of(owner: Engine, job: str) -> uuid.UUID:
    with owner.connect() as connection:
        found: uuid.UUID = connection.execute(
            text("SELECT org_id FROM jobs WHERE id = :j"), {"j": job}
        ).scalar_one()
        return found


def demo_job(http: httpx.Client, pdf: Pdf, files: int = 1) -> str:
    key = {"Idempotency-Key": uuid.uuid4().hex}
    made = http.post("/api/jobs", json={"title": "Try", "entitled": True}, headers=key).json()
    for _ in range(files):
        headers = {"Idempotency-Key": uuid.uuid4().hex, "X-Filename": "a.pdf"}
        body = pdf(f"{SECRET}\n{PYTHON}\n{uuid.uuid4()}")
        reply = http.post(f"/api/jobs/{made['id']}/resumes", content=body, headers=headers)
        assert reply.status_code == 201, reply.text
    return str(made["id"])


@pytest.mark.parametrize("how", ["sign out", "time is up"])
def test_S_PRV_01_a_demo_leaves_nothing(
    demo_server: Server,
    drain: Drain,
    pdf: Pdf,
    owner: Engine,
    worker_engine: Engine,
    settings: Settings,
    how: str,
) -> None:
    http = demo(demo_server)
    org = org_of(owner, demo_job(http, pdf))
    drain()
    [path] = files(owner, org)
    assert path.exists() and everything(owner, org)["documents"] == 1
    if how == "sign out":
        assert http.post("/api/auth/logout").status_code == 204
    else:
        with owner.begin() as connection:
            connection.execute(
                text("UPDATE orgs SET expires_at = now() - interval '1 second' WHERE id = :o"),
                {"o": org},
            )
        deletion.expire(worker_engine, settings)
    while deletion.finish(worker_engine, settings):
        pass
    assert everything(owner, org) == {}
    with owner.connect() as connection:
        assert not connection.scalar(text("SELECT count(*) FROM orgs WHERE id = :o"), {"o": org})
    assert not path.exists()
    assert http.get("/api/auth/me").status_code == 401


def test_S_DEMO_01_limits_are_refused_politely_and_nothing_paid_is_called(
    demo_server: Server, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from app import llm

    def paid(*_: Any) -> Any:
        raise AssertionError("a demo must not reach the model")

    monkeypatch.setattr(llm, "Claude", paid)
    http = demo(demo_server)
    job = demo_job(http, pdf, settings.demo_max_files)
    headers = {"Idempotency-Key": uuid.uuid4().hex, "X-Filename": "a.pdf"}
    more = http.post(f"/api/jobs/{job}/resumes", content=pdf("one more"), headers=headers)
    assert more.status_code == 429 and "Thank you" in more.json()["detail"]
    big = pdf("x") + b"\0" * settings.demo_max_bytes
    assert http.post(f"/api/jobs/{job}/resumes", content=big, headers=headers).status_code == 413
    # Even with the paid model switched on for everybody else.
    worker = Worker(worker_engine, settings.model_copy(update={"llm_extraction": True}))
    while worker.run_one():
        pass
    org = org_of(owner, job)
    assert everything(owner, org).get("llm_usage") is None
    with owner.connect() as connection:
        methods = connection.execute(
            text("SELECT DISTINCT method FROM documents WHERE org_id = :o"), {"o": org}
        ).scalars()
        assert list(methods) == ["rules"]
    replies = [
        httpx.post(f"{demo_server.url}/api/demo", headers={"Origin": ORIGIN})
        for _ in range(settings.demo_per_minute)
    ]
    assert replies[-1].status_code == 429
    assert replies[-1].json()["detail"] == "The demo is busy. Please try again in a minute."
    assert "email" in http.get("/api/auth/me").json()


def test_the_demo_is_off_by_default_and_the_api_can_make_no_real_account(
    server: Server, app_engine: Engine
) -> None:
    assert httpx.post(f"{server.url}/api/demo", headers={"Origin": ORIGIN}).status_code == 404
    org = uuid.uuid4()
    for ends in ("NULL", "now() + interval '2 days'"):
        with (
            pytest.raises(Exception, match="row-level security"),
            tenant(app_engine, org) as session,
        ):
            session.execute(
                text(f"INSERT INTO orgs (id, name, expires_at) VALUES (:o, 'x', {ends})"),  # noqa: S608
                {"o": org},
            )


def test_S_PRV_03_a_link_to_the_original_is_short_lived_and_personal(
    recruiter: Any, pdf: Pdf, settings: Settings, owner: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    person, stranger = recruiter(), recruiter()
    job, data = person.new_job(), pdf(PYTHON)
    candidate = person.upload(job, data).json()["id"]
    url = person.http.post(f"/api/candidates/{candidate}/file-link").json()["url"]
    good = person.http.get(url)
    assert good.status_code == 200 and good.content == data
    assert good.headers["content-disposition"] == 'attachment; filename="resume.pdf"'
    assert good.headers["x-content-type-options"] == "nosniff"

    assert stranger.http.post(f"/api/candidates/{candidate}/file-link").status_code == 404
    assert stranger.http.get(url).status_code == 404
    assert httpx.get(f"{person.http.base_url}{url}").status_code == 401
    bare, query = url.split("?")
    later = query.replace("expires=", "expires=1")  # a later time, the old signature
    for bad in (bare, f"{bare}?{later}", url[:-1] + ("0" if url[-1] != "0" else "1")):
        assert person.http.get(bad).status_code == 403
    now = time.time()
    monkeypatch.setattr("app.routes.time.time", lambda: now + settings.link_seconds + 2)
    assert person.http.get(url).status_code == 403
    monkeypatch.undo()
    with owner.connect() as connection:
        opened = connection.execute(
            text("SELECT count(*) FROM audit_log WHERE subject_id = :c AND action='resume.opened'"),
            {"c": candidate},
        ).scalar_one()
    assert opened == 1


def test_X_OPS_03_a_backup_restores_and_what_was_deleted_stays_deleted(
    recruiter: Any, drain: Drain, pdf: Pdf, owner: Engine, app_engine: Engine,
    worker_engine: Engine, settings: Settings, tmp_path: Path,
) -> None:  # fmt: skip
    person = recruiter()
    _, (gone, kept) = filled(person, drain, pdf)
    folder = backup(settings, tmp_path)
    raw = (folder / "db.dump.enc").read_bytes()
    assert b"PGDMP" not in raw[:64] and b"CREATE TABLE" not in raw
    before = everything(owner, person.org_id)

    assert person.http.delete(f"/api/candidates/{gone}").status_code == 204
    while deletion.finish(worker_engine, settings):
        pass
    after = everything(owner, person.org_id)
    [path] = files(owner, person.org_id)
    content = path.read_bytes()
    path.unlink()  # the disk was lost as well

    name = f"{TEST_DB}_restored"
    try:
        result = restore(settings, folder, name)
        assert result["deleted_again"] >= 1 and result["files_copied"] >= 2
        restored = create_engine(owner.url.set(database=name))
        try:
            found = everything(restored, person.org_id)
            same = ("documents", "extracted_fields", "pair_scores", "requirements", "resume_files")
            assert {t: found[t] for t in same} == {t: after[t] for t in same}
            assert found["documents"] < before["documents"]
            with restored.connect() as connection:
                query = "SELECT id FROM candidates WHERE org_id = :o"
                ids = connection.execute(text(query), {"o": person.org_id}).scalars().all()
                version = connection.scalar(text("SELECT version_num FROM alembic_version"))
            assert [str(i) for i in ids] == [kept] and version
            assert files(restored, person.org_id) == [path]
        finally:
            restored.dispose()
        assert path.read_bytes() == content
        with pytest.raises(SystemExit):
            restore(settings, folder, name)  # never over an existing database
    finally:
        admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def test_old_backups_are_removed(
    settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("scripts.backup._tool", lambda *_, **__: b"PGDMP")
    old, mine = tmp_path / "20200101T000000000000Z", tmp_path / "holiday-pictures"
    old.mkdir()
    mine.mkdir()
    made = backup(settings, tmp_path)
    assert {p.name for p in tmp_path.iterdir()} == {made.name, mine.name}
    assert json.loads((made / "about.json").read_text())["sha256"]


def test_strays_on_disk_are_removed_but_known_files_stay(
    recruiter: Any, pdf: Pdf, owner: Engine, worker_engine: Engine, settings: Settings
) -> None:
    import os

    person = recruiter()
    person.upload(person.new_job(), pdf(PYTHON))
    [known] = files(owner, person.org_id)
    stray = storage._path(storage.save(b"left behind"))
    fresh = storage._path(storage.save(b"still uploading"))
    for path in (known, stray):
        os.utime(path, (0, 0))
    deletion.strays(worker_engine)
    assert (known.exists(), stray.exists(), fresh.exists()) == (True, False, True)
    fresh.unlink()
