"""Sessions, CSRF, rate limits, secrets and logs."""

import json
import re
import shutil
import subprocess
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import Engine, text

from app.config import Settings
from conftest import ORIGIN, PASSWORD, NewRecruiter, Server, add_user, api_routes


def test_X_SEC_01_no_expired_or_tampered_session(
    server: Server, owner: Engine, recruiter: NewRecruiter
) -> None:
    routes = [
        (method, re.sub(r"\{\w+\}", str(uuid.uuid4()), path))
        for method, path in api_routes()
        if path not in ("/api/auth/login", "/api/demo", "/api/about")
    ]
    assert len(routes) >= 7
    with httpx.Client(base_url=server.url, headers={"Origin": ORIGIN}) as anonymous:
        for method, path in routes:
            assert anonymous.request(method, path).status_code == 401, (method, path)

    user = recruiter()
    user.new_job("hidden title")
    name, token = next(iter(user.http.cookies.items()))
    tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
    for bad in (tampered, "", "x" * 5000):
        reply = httpx.get(f"{server.url}/api/jobs", headers={"Cookie": f"{name}={bad}"})
        assert reply.status_code == 401
        assert "hidden title" not in reply.text

    with owner.begin() as connection:
        connection.execute(
            text("UPDATE sessions SET expires_at = :t WHERE org_id = :o"),
            {"t": datetime.now(UTC) - timedelta(seconds=1), "o": user.org_id},
        )
    assert user.http.get("/api/jobs").status_code == 401


def test_X_SEC_01_signing_out_ends_the_session_on_the_server(
    server: Server, recruiter: NewRecruiter
) -> None:
    user = recruiter()
    cookies = dict(user.http.cookies)
    assert user.http.post("/api/auth/logout").status_code == 204
    replay = httpx.get(f"{server.url}/api/jobs", cookies=cookies)
    assert replay.status_code == 401


def test_session_cookie_flags(server: Server, owner: Engine) -> None:
    email = f"{uuid.uuid4().hex}@test.example"
    add_user(owner, email)
    reply = httpx.post(
        f"{server.url}/api/auth/login",
        json={"email": email.upper(), "password": PASSWORD},
        headers={"Origin": ORIGIN},
    )
    cookie = reply.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


def test_X_SEC_02_state_change_without_csrf_proof_is_rejected(recruiter: NewRecruiter) -> None:
    user = recruiter()
    good = user.http.headers["X-CSRF-Token"]
    body = {"title": "x", "entitled": True}
    key = {"Idempotency-Key": uuid.uuid4().hex}
    for headers in (
        {"X-CSRF-Token": ""},
        {"X-CSRF-Token": "wrong"},
        {"X-CSRF-Token": good, "Origin": "https://evil.example"},
        {"X-CSRF-Token": good, "Origin": "null"},
    ):
        reply = user.http.post("/api/jobs", json=body, headers=key | headers)
        assert reply.status_code == 403, headers
    assert user.http.get("/api/jobs").json()["items"] == []
    assert user.http.post("/api/jobs", json=body, headers=key).status_code == 201


def test_X_SEC_02_sign_in_from_another_site_is_rejected(server: Server) -> None:
    for headers in ({}, {"Origin": "https://evil.example"}):
        reply = httpx.post(
            f"{server.url}/api/auth/login",
            json={"email": "a@test.example", "password": "x"},
            headers=headers,
        )
        assert reply.status_code == 403


def test_X_SEC_03_rate_limits_per_session_and_per_address(
    owner: Engine, settings: Settings, recruiter: NewRecruiter
) -> None:
    tight = settings.model_copy(
        update={"session_requests_per_minute": 5, "requests_per_minute": 12, "login_per_minute": 3}
    )
    a, b = recruiter(), recruiter()
    with Server(tight) as limited:

        def burst(user: httpx.Client, n: int) -> list[int]:
            cookies = dict(user.cookies)
            return [
                httpx.get(f"{limited.url}/api/auth/me", cookies=cookies).status_code
                for _ in range(n)
            ]

        assert burst(a.http, 7) == [200] * 5 + [429] * 2  # session limit
        assert burst(b.http, 7) == [200] * 5 + [429] * 2  # own session budget, then the address

        attempts = [
            httpx.post(
                f"{limited.url}/api/auth/login",
                json={"email": a.email, "password": "guess"},
                headers={"Origin": ORIGIN},
            ).status_code
            for _ in range(5)
        ]
        assert attempts == [401, 401, 401, 429, 429]


def test_X_SEC_05_logs_hold_no_personal_data(
    recruiter: NewRecruiter,
) -> None:
    import logging

    from app.logs import JsonFormatter, log, setup_logging

    setup_logging()

    lines: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            lines.append(JsonFormatter().format(record))

    handler = Capture()
    root = logging.getLogger()
    root.addHandler(handler)
    level = root.level
    root.setLevel(logging.INFO)
    try:
        user = recruiter()
        job = user.new_job()
        body = b"%PDF-1.4 Zorblax Quimby zorblax@mail.example +91 98765 43210"
        user.upload(job, body, "Zorblax_Quimby.pdf")
        user.http.get("/api/jobs?note=zorblax@mail.example")
        try:
            raise ValueError("Zorblax Quimby zorblax@mail.example")
        except ValueError:
            log.exception("failed", extra={"filename_given": "Zorblax_Quimby.pdf"})
    finally:
        root.removeHandler(handler)
        root.setLevel(level)
    everything = "\n".join(lines)
    assert len(lines) >= 4
    for secret in ("orblax", "98765", user.email, PASSWORD, user.http.headers["X-CSRF-Token"]):
        assert secret not in everything
    assert all(json.loads(line)["event"] for line in lines)


@pytest.mark.skipif(shutil.which("gitleaks") is None, reason="gitleaks is not installed")
def test_X_SEC_05_repository_holds_no_secrets() -> None:
    from conftest import BACKEND

    result = subprocess.run(
        ["gitleaks", "git", "--no-banner", "--redact", str(BACKEND.parent)],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr


def test_oversized_bodies_are_refused_while_reading(
    recruiter: NewRecruiter, settings: Settings
) -> None:
    user = recruiter()
    big = "x" * (settings.max_json_bytes + 1)
    assert user.http.post("/api/jobs", json={"title": big}).status_code == 413

    def chunks() -> Iterator[bytes]:  # no Content-Length, so the limit must count bytes
        for _ in range(settings.max_upload_bytes // 65536 + 2):
            yield b"%PDF-" + b"0" * 65531

    job = user.new_job()
    reply = user.http.post(
        f"/api/jobs/{job}/resumes",
        content=chunks(),
        headers={"Idempotency-Key": uuid.uuid4().hex, "X-Filename": "big.pdf"},
    )
    assert reply.status_code == 413
    assert "5 MB" in reply.json()["detail"]
