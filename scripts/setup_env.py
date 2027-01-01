"""Write a git-ignored .env with random local credentials. Never overwrites an existing file."""

import base64
import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / ".env"


def main() -> None:
    if ENV.exists():
        print(".env already exists, leaving it alone")
        return
    project = os.environ.get("COMPOSE_PROJECT_NAME", "shortlist")
    volume = ["docker", "volume", "inspect", f"{project}_dbdata"]
    if shutil.which("docker") and subprocess.run(volume, capture_output=True).returncode == 0:
        sys.exit(
            f"Another copy of this project already has a database named {project}_dbdata, and its\n"
            "password is not known here. To run a second copy next to it, choose other names:\n"
            "  COMPOSE_PROJECT_NAME=shortlist2 DB_PORT=5452 API_PORT=8030 WEB_PORT=3030 make setup"
        )
    db_port = os.environ.get("DB_PORT", "5442")
    api_port = os.environ.get("API_PORT", "8020")
    web_port = os.environ.get("WEB_PORT", "3020")
    owner, app, worker = (secrets.token_urlsafe(24) for _ in range(3))
    file_key = base64.b64encode(secrets.token_bytes(32)).decode()

    def url(user: str, password: str) -> str:
        return f"postgresql+psycopg://{user}:{password}@127.0.0.1:{db_port}/shortlist"

    lines = [
        f"COMPOSE_PROJECT_NAME={project}",
        f"DB_PORT={db_port}",
        f"DB_OWNER_PASSWORD={owner}",
        f"DATABASE_URL_OWNER={url('app_owner', owner)}",
        f"DATABASE_URL_APP={url('shortlist_app', app)}",
        f"DATABASE_URL_WORKER={url('shortlist_worker', worker)}",
        f"FILE_ENCRYPTION_KEY={file_key}",
        f"UPLOAD_DIR={ROOT / 'var' / 'uploads'}",
        "API_HOST=127.0.0.1",
        f"API_PORT={api_port}",
        f"API_URL=http://127.0.0.1:{api_port}",
        f"WEB_PORT={web_port}",
        f"ALLOWED_ORIGINS=http://localhost:{web_port},http://127.0.0.1:{web_port}",
        "COOKIE_SECURE=false",
        "SEED_USER_EMAIL=recruiter@demo.example",
        f"SEED_USER_PASSWORD={secrets.token_urlsafe(12)}",
        "LLM_EXTRACTION=false",
        "DEMO_ENABLED=true",
    ]
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write("\n".join(lines) + "\n")
    print("wrote .env with random local credentials")


if __name__ == "__main__":
    sys.exit(main())
