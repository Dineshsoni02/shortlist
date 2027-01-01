"""Organisation isolation."""

import uuid
from collections.abc import Callable

import pytest
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.exc import DBAPIError

from app.db import UnsafeRole, assert_safe_role, make_engine, tenant, transaction
from app.models import Candidate, Job
from conftest import NewRecruiter, api_routes

Pdf = Callable[[str], bytes]


def test_X_TEN_01_every_endpoint_refuses_another_organisations_ids(
    recruiter: NewRecruiter, pdf: Pdf, drain: Callable[[], int]
) -> None:
    a, b = recruiter(), recruiter()
    job_b = b.new_job("Secret project Zanzibar")
    candidate = b.upload(job_b, pdf("B only"), "private-name.pdf").json()["id"]
    drain()
    b.http.post(f"/api/candidates/{candidate}/confirm", json={"hide": []})
    asked = b.http.post(
        f"/api/candidates/{candidate}/decision",
        json={"status": "rejected"},
        headers={"Idempotency-Key": uuid.uuid4().hex},
    ).json()["id"]
    ids = {"job_id": job_b, "candidate_id": candidate, "approval_id": asked}

    tried = 0
    for method, path in api_routes():
        if "{" not in path:
            continue
        reply = a.http.request(
            method,
            path.format(**ids),
            content=pdf("from A") if path.endswith("/resumes") and method == "POST" else None,
            json=None
            if path.endswith("/resumes")
            else {"items": [], "status": "rejected", "approve": True},
            headers={"Idempotency-Key": uuid.uuid4().hex, "X-Filename": "a.pdf"},
        )
        assert reply.status_code in (403, 404), f"{method} {path} gave {reply.status_code}"
        for secret in ("Zanzibar", "private-name", candidate):
            assert secret not in reply.text
        tried += 1
    assert tried >= 11
    assert a.http.get("/api/jobs").json()["items"] == []


def test_X_TEN_02_row_security_holds_when_code_forgets_the_filter(
    app_engine: Engine, recruiter: NewRecruiter, pdf: Pdf
) -> None:
    a, b = recruiter(), recruiter()
    b.upload(b.new_job(), pdf("row security"))
    a.new_job()
    with transaction(app_engine) as session:  # no organisation set at all
        for table in (Job, Candidate):
            assert session.scalars(select(table)).all() == []
    with tenant(app_engine, a.org_id) as session:  # organisation A, no WHERE clause
        assert {job.org_id for job in session.scalars(select(Job))} == {a.org_id}
        assert session.scalars(select(Candidate)).all() == []


def test_X_TEN_02_writing_into_another_organisation_is_refused(
    app_engine: Engine, recruiter: NewRecruiter
) -> None:
    a, b = recruiter(), recruiter()
    with pytest.raises(DBAPIError, match="row-level security"), tenant(app_engine, a.org_id) as s:
        s.add(Job(org_id=b.org_id, title="x", description="", created_by=uuid.uuid4()))


def test_X_TEN_03_start_is_refused_for_an_owner_or_bypassing_role(
    owner: Engine, app_engine: Engine, worker_engine: Engine
) -> None:
    assert_safe_role(app_engine)
    assert_safe_role(worker_engine)
    with pytest.raises(UnsafeRole):
        assert_safe_role(owner)

    # A role that is not a superuser but owns the tables' owner role is just as unsafe.
    role = f"t_{uuid.uuid4().hex[:8]}"
    with owner.begin() as connection:
        connection.execute(text(f"CREATE ROLE {role} LOGIN PASSWORD 'fixture' IN ROLE app_owner"))
    url = app_engine.url.set(username=role, password="fixture")
    engine = create_engine(url)
    try:
        with pytest.raises(UnsafeRole, match="owns tables"):
            assert_safe_role(engine)
    finally:
        engine.dispose()
        with owner.begin() as connection:
            connection.execute(text(f"DROP ROLE {role}"))


def test_X_TEN_03_start_is_refused_if_a_table_lost_its_protection(
    owner: Engine, app_engine: Engine
) -> None:
    with owner.begin() as connection:
        connection.execute(text("ALTER TABLE consents NO FORCE ROW LEVEL SECURITY"))
    try:
        with pytest.raises(UnsafeRole, match="1 tenant tables"):
            assert_safe_role(app_engine)
    finally:
        with owner.begin() as connection:
            connection.execute(text("ALTER TABLE consents FORCE ROW LEVEL SECURITY"))


def test_X_TEN_04_pooled_connection_does_not_keep_the_previous_organisation(
    app_engine: Engine, recruiter: NewRecruiter
) -> None:
    a, b = recruiter(), recruiter()
    a.new_job()
    b.new_job()
    single = make_engine(app_engine.url.render_as_string(hide_password=False), 1)
    try:
        seen = []
        for org in (a.org_id, b.org_id, a.org_id):
            with tenant(single, org) as session:
                pid = session.scalar(text("SELECT pg_backend_pid()"))
                seen.append((pid, {job.org_id for job in session.scalars(select(Job))}))
            with transaction(single) as session:
                assert session.scalar(text("SELECT pg_backend_pid()")) == pid
                assert session.scalars(select(Job)).all() == []
        assert len({pid for pid, _ in seen}) == 1, "the test needs one shared connection"
        assert [orgs for _, orgs in seen] == [{a.org_id}, {b.org_id}, {a.org_id}]
    finally:
        single.dispose()


def test_worker_role_sees_the_queue_but_no_documents(
    worker_engine: Engine, recruiter: NewRecruiter, pdf: Pdf
) -> None:
    b = recruiter()
    b.upload(b.new_job(), pdf("worker role"))
    with transaction(worker_engine) as session:
        assert session.scalar(text("SELECT count(*) FROM processing_jobs")) == 1
        assert session.scalar(text("SELECT count(*) FROM resume_files")) == 0
        assert session.scalar(text("SELECT count(*) FROM candidates")) == 0
