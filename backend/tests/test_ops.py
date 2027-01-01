"""Health checks, migrations, start-up checks."""

import contextlib
import os
import socket
import subprocess
import sys
import threading
import uuid

import httpx
from alembic import command
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from app.cli import alembic_config
from app.config import Settings
from app.worker import Worker
from conftest import BACKEND, TEST_DB, Server, admin_sql, free_port


class Link:
    """A TCP forwarder in front of Postgres that can be cut, to fake a database outage
    without touching the container."""

    def __init__(self, target: tuple[str, int]) -> None:
        self.port = free_port()
        self.target = target
        self.open: list[socket.socket] = []
        self.listener = socket.create_server(("127.0.0.1", self.port))
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while True:
            try:
                near, _ = self.listener.accept()
            except OSError:
                return
            far = socket.create_connection(self.target)
            self.open += [near, far]
            for a, b in ((near, far), (far, near)):
                threading.Thread(target=self._copy, args=(a, b), daemon=True).start()

    @staticmethod
    def _copy(a: socket.socket, b: socket.socket) -> None:
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass

    def cut(self) -> None:
        # shutdown() also wakes the thread blocked in accept(); close() alone may not.
        for item in [self.listener, *self.open]:
            with contextlib.suppress(OSError):
                item.shutdown(socket.SHUT_RDWR)
            item.close()


def test_X_OPS_01_health_and_readiness_with_the_database_up_then_down(
    settings: Settings, worker_engine: Engine
) -> None:
    Worker(worker_engine, settings).beat()
    assert settings.database_url_app
    url = make_url(settings.database_url_app)
    link = Link((url.host or "", url.port or 5432))
    through = url.set(host="127.0.0.1", port=link.port).render_as_string(hide_password=False)
    with Server(settings.model_copy(update={"database_url_app": through})) as server:
        assert httpx.get(f"{server.url}/healthz").status_code == 200
        ready = httpx.get(f"{server.url}/readyz")
        assert (ready.status_code, ready.json()) == (200, {"database": True, "worker": True})
        link.cut()
        assert httpx.get(f"{server.url}/healthz").status_code == 200
        down = httpx.get(f"{server.url}/readyz", timeout=15)
        assert (down.status_code, down.json()["database"]) == (503, False)


def test_X_OPS_01_not_ready_without_a_live_worker(owner: Engine, server: Server) -> None:
    with owner.begin() as connection:
        connection.execute(text("DELETE FROM worker_heartbeats"))
    reply = httpx.get(f"{server.url}/readyz")
    assert (reply.status_code, reply.json()) == (503, {"database": True, "worker": False})


def test_X_OPS_02_migrations_apply_to_an_empty_database_and_roll_back(
    owner: Engine,
) -> None:
    name = f"{TEST_DB}_migrations"
    admin_sql(f'CREATE DATABASE "{name}"')
    url = owner.url.set(database=name).render_as_string(hide_password=False)
    config = alembic_config(url)
    engine = create_engine(url)
    try:
        command.upgrade(config, "head")
        command.check(config)  # the models and the migrations describe the same tables
        command.downgrade(config, "-1")
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        with engine.connect() as connection:
            left = connection.scalar(
                text(
                    "SELECT count(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name <> 'alembic_version'"
                )
            )
        assert left == 0
    finally:
        engine.dispose()
        admin_sql(f'DROP DATABASE "{name}" WITH (FORCE)')


def test_missing_settings_stop_the_start_with_a_clear_message() -> None:
    env = {k: v for k, v in os.environ.items() if k != "FILE_ENCRYPTION_KEY"}
    result = subprocess.run(
        [sys.executable, "-m", "app.worker"], env=env, cwd=BACKEND, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert "file_encryption_key" in result.stderr.lower()


def test_files_are_encrypted_on_disk() -> None:
    from app import storage
    from app.storage import _path

    marker = b"plain text marker " + uuid.uuid4().hex.encode()
    key = storage.save(marker)
    assert marker not in _path(key).read_bytes()
    assert storage.load(key) == marker
    storage.delete(key)
    assert not _path(key).exists()
