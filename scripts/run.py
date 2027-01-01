"""Start the whole stack natively, in the foreground. Ctrl+C stops everything it started.

python scripts/run.py dev             API, worker and web with hot reload
python scripts/run.py e2e [args...]   production web build, own database and ports, browser tests
python scripts/run.py load            300 resumes through an API and a worker of their own
"""

import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
BACKEND, WEB = ROOT / "backend", ROOT / "web"


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    for line in (ROOT / ".env").read_text().splitlines():
        name, _, value = line.partition("=")
        if name and not name.startswith("#"):
            env.setdefault(name, value)
    return env


def python(*args: str) -> list[str]:
    return [str(BACKEND / ".venv" / "bin" / "python"), "-m", *args]


def prepare_database(env: dict[str, str]) -> None:
    for step in ("bootstrap", "migrate", "seed"):
        subprocess.run(python("app.cli", step), cwd=BACKEND, env=env, check=True)


def wait_for(url: str, children: list[subprocess.Popen[bytes]], seconds: int = 60) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if any(child.poll() is not None for child in children):
            raise SystemExit("A process stopped while starting. See the output above.")
        try:
            with urllib.request.urlopen(url, timeout=2) as reply:
                if reply.status < 500:
                    return
        except OSError:
            time.sleep(0.3)
    raise SystemExit(f"{url} did not answer within {seconds} seconds")


def stop(children: list[subprocess.Popen[bytes]]) -> None:
    """Each child leads its own process group, so this reaches only what we started."""
    for child in children:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
    for child in children:
        try:
            child.wait(15)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)


def start(command: list[str], cwd: Path, env: dict[str, str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(command, cwd=cwd, env=env, start_new_session=True)


def dev(env: dict[str, str]) -> int:
    prepare_database(env)
    web_url = f"http://localhost:{env['WEB_PORT']}"
    children: list[subprocess.Popen[bytes]] = []
    try:
        children.append(start(python("app.main"), BACKEND, env))
        children.append(start(python("app.worker"), BACKEND, env))
        next_dev = [str(WEB / "node_modules/.bin/next"), "dev", "-H", "127.0.0.1"]
        children.append(start([*next_dev, "-p", env["WEB_PORT"]], WEB, env))
        wait_for(f"{env['API_URL']}/readyz", children)
        wait_for(f"{web_url}/sign-in", children)
        print(f"\nReady: {web_url}   sign-in details: make show-login   stop: Ctrl+C\n", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        stop(children)


@contextmanager
def sandbox(env: dict[str, str], web: bool) -> Iterator[None]:
    """API and worker (and the built web app) with their own database, files and ports."""
    api_port, web_port = env.get("E2E_API_PORT", "8021"), env.get("E2E_WEB_PORT", "3021")
    database = f"shortlist_e2e_{os.getpid()}"
    for name in ("DATABASE_URL_OWNER", "DATABASE_URL_APP", "DATABASE_URL_WORKER"):
        env[name] = urlunsplit(urlsplit(env[name])._replace(path=f"/{database}"))
    psql = "docker compose exec -T db psql -q -U app_owner -d postgres -c".split()  # noqa: SIM905
    uploads = tempfile.mkdtemp(prefix="shortlist-e2e-")
    env |= {
        "UPLOAD_DIR": uploads,
        "API_PORT": api_port,
        "API_URL": f"http://127.0.0.1:{api_port}",
        "ALLOWED_ORIGINS": f"http://localhost:{web_port}",
        "LLM_EXTRACTION": "false",
        "LOGIN_PER_MINUTE": "1000",
        "DEMO_ENABLED": "true",
        "DEMO_PER_MINUTE": "100",
        "E2E_BASE_URL": f"http://localhost:{web_port}",
    }
    children: list[subprocess.Popen[bytes]] = []
    subprocess.run([*psql, f'CREATE DATABASE "{database}"'], cwd=ROOT, env=env, check=True)
    try:
        prepare_database(env)
        children.append(start(python("app.main"), BACKEND, env))
        children.append(start(python("app.worker"), BACKEND, env))
        if web:
            next_build = [str(WEB / "node_modules/.bin/next"), "build"]
            subprocess.run(next_build, cwd=WEB, env=env, check=True)
            standalone = WEB / ".next/standalone"
            for folder in (".next/static", "public"):
                shutil.copytree(WEB / folder, standalone / folder, dirs_exist_ok=True)
            web_env = env | {"PORT": web_port, "HOSTNAME": "127.0.0.1", "NODE_ENV": "production"}
            children.append(start(["node", "server.js"], standalone, web_env))
            wait_for(f"{env['E2E_BASE_URL']}/sign-in", children)
        wait_for(f"{env['API_URL']}/readyz", children)
        yield
    finally:
        stop(children)
        drop = f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)'
        subprocess.run([*psql, drop], cwd=ROOT, env=env, check=False)
        shutil.rmtree(uploads, ignore_errors=True)


def e2e(env: dict[str, str], args: list[str]) -> int:
    with sandbox(env, web=True):
        command = [str(WEB / "node_modules/.bin/playwright"), "test", *args]
        return subprocess.run(command, cwd=WEB, env=env).returncode


def load(env: dict[str, str]) -> int:
    with sandbox(env, web=False):
        command = [str(BACKEND / ".venv/bin/python"), str(ROOT / "scripts/load.py")]
        return subprocess.run(command, cwd=BACKEND, env=env | {"PYTHONPATH": str(ROOT)}).returncode


def interrupt(*_: object) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    # A closed terminal or a plain `kill` must stop the apps too, just as Ctrl+C does.
    for name in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, interrupt)
    match sys.argv[1:]:
        case ["dev"]:
            sys.exit(dev(load_env()))
        case ["e2e", *rest]:
            sys.exit(e2e(load_env(), rest))
        case ["load"]:
            sys.exit(load(load_env()))
        case _:
            sys.exit(__doc__)
