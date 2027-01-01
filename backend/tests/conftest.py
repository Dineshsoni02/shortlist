"""Tests run against the real Postgres from docker-compose, in their own throwaway database,
and talk to the API over HTTP through a real server."""

import os
import tempfile
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
import uvicorn
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

TEST_DB = f"shortlist_test_{os.getpid()}"
ORIGIN = "http://test.local"
PASSWORD = "correct horse battery"


def _with_db(name: str, database: str) -> str:
    url = make_url(os.environ[name]).set(database=database)
    return url.render_as_string(hide_password=False)


if "DATABASE_URL_OWNER" not in os.environ:
    raise pytest.UsageError("Run the tests with `make test` (it loads .env)")

_maintenance_url = _with_db("DATABASE_URL_OWNER", "postgres")
for _name in ("DATABASE_URL_OWNER", "DATABASE_URL_APP", "DATABASE_URL_WORKER"):
    os.environ[_name] = _with_db(_name, TEST_DB)
_files = tempfile.TemporaryDirectory(prefix="shortlist-test-")
os.environ.update(
    UPLOAD_DIR=_files.name,
    ALLOWED_ORIGINS=ORIGIN,
    COOKIE_SECURE="false",
    LLM_EXTRACTION="false",
    RETRY_BASE_SECONDS="0",
)
os.environ.pop("DEMO_ENABLED", None)  # .env switches it on; the tests check the real default

from app.auth import hasher  # noqa: E402
from app.cli import bootstrap, migrate  # noqa: E402
from app.config import Settings, get_settings  # noqa: E402
from app.db import make_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Org, User  # noqa: E402
from app.worker import Worker  # noqa: E402

_PASSWORD_HASH = hasher.hash(PASSWORD)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


def admin_sql(statement: str) -> None:
    engine = create_engine(_maintenance_url, isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        connection.execute(text(statement))
    engine.dispose()


@pytest.fixture(scope="session")
def owner(settings: Settings) -> Iterator[Engine]:
    """Owner connection: only for arranging data and inspecting it past row security."""
    admin_sql(f'CREATE DATABASE "{TEST_DB}"')
    assert settings.database_url_owner
    assert settings.database_url_app and settings.database_url_worker
    bootstrap(settings.database_url_owner, settings.database_url_app, settings.database_url_worker)
    try:
        migrate(settings.database_url_owner)
        engine = create_engine(settings.database_url_owner)
        yield engine
        engine.dispose()
    finally:
        admin_sql(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)')


@pytest.fixture(scope="session")
def app_engine(owner: Engine, settings: Settings) -> Iterator[Engine]:
    assert settings.database_url_app
    engine = make_engine(settings.database_url_app, 5)
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def worker_engine(owner: Engine, settings: Settings) -> Iterator[Engine]:
    assert settings.database_url_worker
    engine = make_engine(settings.database_url_worker, 5)
    yield engine
    engine.dispose()


def free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
        return port


class Server:
    def __init__(self, settings: Settings) -> None:
        port = free_port()
        self.url = f"http://127.0.0.1:{port}"
        self.app = create_app(settings)
        config = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=port,
            log_config=None,
            access_log=False,
            timeout_graceful_shutdown=1,
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> "Server":
        self._thread.start()
        while not self._server.started:
            time.sleep(0.01)
        return self

    def __exit__(self, *_: object) -> None:
        self._server.should_exit = True
        self._thread.join(10)


@pytest.fixture(scope="session")
def server(owner: Engine, settings: Settings) -> Iterator[Server]:
    with Server(settings) as running:
        yield running


@dataclass
class Recruiter:
    """A signed-in user of a fresh organisation."""

    http: httpx.Client
    org_id: uuid.UUID
    email: str

    def new_job(self, title: str = "Backend engineer") -> str:
        reply = self.http.post(
            "/api/jobs",
            json={"title": title, "entitled": True},
            headers={"Idempotency-Key": uuid.uuid4().hex},
        )
        assert reply.status_code == 201, reply.text
        job_id: str = reply.json()["id"]
        return job_id

    def upload(
        self, job_id: str, data: bytes, name: str = "resume.pdf", key: str | None = None
    ) -> httpx.Response:
        return self.http.post(
            f"/api/jobs/{job_id}/resumes",
            content=data,
            headers={"Idempotency-Key": key or uuid.uuid4().hex, "X-Filename": name},
        )

    def resumes(self, job_id: str) -> list[dict[str, object]]:
        items: list[dict[str, object]] = self.http.get(f"/api/jobs/{job_id}/resumes").json()[
            "items"
        ]
        return items


def add_user(owner: Engine, email: str) -> uuid.UUID:
    with Session(owner) as session, session.begin():
        org = Org(id=uuid.uuid4(), name="Test org")
        session.add(org)
        session.flush()
        session.add(User(org_id=org.id, email=email, password_hash=_PASSWORD_HASH))
        return org.id


NewRecruiter = Callable[[], Recruiter]


@pytest.fixture
def recruiter(server: Server, owner: Engine) -> Iterator[NewRecruiter]:
    made: list[Recruiter] = []

    def make() -> Recruiter:
        email = f"{uuid.uuid4().hex[:10]}@test.example"
        org_id = add_user(owner, email)
        http = httpx.Client(base_url=server.url, headers={"Origin": ORIGIN}, timeout=20)
        server.app.state.limiter._counts.clear()
        reply = http.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert reply.status_code == 200, reply.text
        http.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        made.append(Recruiter(http, org_id, email))
        return made[-1]

    yield make
    for user in made:
        user.http.close()
        with owner.begin() as connection:
            connection.execute(text("DELETE FROM jobs WHERE org_id = :id"), {"id": user.org_id})
            connection.execute(text("DELETE FROM orgs WHERE id = :id"), {"id": user.org_id})


@pytest.fixture
def drain(worker_engine: Engine, settings: Settings) -> Callable[[], int]:
    """Run the worker in this process until the queue is empty."""
    worker = Worker(worker_engine, settings)

    def run() -> int:
        count = 0
        while worker.run_one():
            count += 1
        return count

    return run


@pytest.fixture
def pdf() -> Callable[[str], bytes]:
    """A small valid PDF with the given lines. Unique content gives a unique hash."""

    def make(body: str) -> bytes:
        from io import BytesIO

        from reportlab.pdfgen.canvas import Canvas

        out = BytesIO()
        canvas = Canvas(out, invariant=1)
        y = 800
        for line in body.splitlines():
            canvas.drawString(50, y, line)
            y -= 16
        canvas.save()
        return out.getvalue()

    return make


def api_routes() -> list[tuple[str, str]]:
    """Every (method, path) under /api, read from the router so new routes are covered."""
    from fastapi.routing import APIRoute

    from app.routes import router

    return [
        (method, f"/api{route.path}")
        for route in router.routes
        if isinstance(route, APIRoute)
        for method in sorted((route.methods or set()) - {"HEAD", "OPTIONS"})
    ]


BACKEND = Path(__file__).resolve().parent.parent
