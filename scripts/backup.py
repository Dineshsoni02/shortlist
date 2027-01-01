"""Back up the database and the files, and restore them into a fresh database.

    make backup                                     writes var/backups/<time>/
    make restore FROM=var/backups/<time> INTO=name  into a new database of that name

The dump is encrypted with FILE_ENCRYPTION_KEY; the files already are. So a backup is useless
without the key, and the key is not in it. Backups older than BACKUP_DAYS (7) are removed, so what
was deleted is gone from them after that time too. A restore ends by applying the deletion log and
the retention period again: nothing that was deleted comes back."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from app import deletion
from app.config import Settings, get_settings
from app.crypto import decrypt, encrypt
from app.db import make_engine

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "var/backups"
DAYS = int(os.environ.get("BACKUP_DAYS") or "7")


def _tool(name: str, *args: str, data: bytes | None = None) -> bytes:
    """Postgres' own tools, from the database container, so their version always fits."""
    command = ["docker", "compose", "exec", "-T", "db", name, "-U", "app_owner", *args]
    done = subprocess.run(command, cwd=ROOT, input=data, capture_output=True)
    if done.returncode:
        raise SystemExit(f"{name} failed:\n{done.stderr.decode()[-2000:]}")
    return done.stdout


def _owner(settings: Settings) -> str:
    if not settings.database_url_owner:
        raise SystemExit("DATABASE_URL_OWNER is required")
    return settings.database_url_owner


def backup(settings: Settings, into: Path = BACKUPS) -> Path:
    now = datetime.now(UTC)
    folder = into / now.strftime("%Y%m%dT%H%M%S%fZ")
    partial = folder.with_suffix(".partial")  # renamed when complete
    partial.mkdir(parents=True, mode=0o700)
    database = make_url(_owner(settings)).database or ""
    dump = encrypt(_tool("pg_dump", "-Fc", database), "backup")
    (partial / "db.dump.enc").write_bytes(dump)
    files = 0
    for file in settings.upload_dir.glob("[0-9a-f][0-9a-f]/*"):
        if file.suffix == "":
            target = partial / "files" / file.parent.name / file.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
            files += 1
    about = {"at": now.isoformat(), "sha256": hashlib.sha256(dump).hexdigest(), "files": files}
    (partial / "about.json").write_text(json.dumps(about, indent=1))
    partial.rename(folder)
    for old in into.iterdir():
        if re.fullmatch(r"\d{8}T\d{12}Z", old.name):
            made = datetime.strptime(old.name, "%Y%m%dT%H%M%S%fZ").replace(tzinfo=UTC)
            if made < now - timedelta(days=DAYS):
                shutil.rmtree(old)
    return folder


def restore(settings: Settings, folder: Path, name: str) -> dict[str, int]:
    """`name` must not exist yet, so a restore can never overwrite a database."""
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,50}", name):
        raise SystemExit("INTO needs a plain name: small letters, digits and _")
    dump = (folder / "db.dump.enc").read_bytes()
    about = json.loads((folder / "about.json").read_text())
    if hashlib.sha256(dump).hexdigest() != about["sha256"]:
        raise SystemExit("The dump is not the one that was written. Use another backup.")
    _tool("createdb", name)
    _tool("pg_restore", "-d", name, "--exit-on-error", data=decrypt(dump, "backup"))
    copied = 0
    for file in folder.glob("files/*/*"):
        target = settings.upload_dir / file.parent.name / file.name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copyfile(file, target)
            target.chmod(0o600)
            copied += 1
    owner = create_engine(make_url(_owner(settings)).set(database=name), hide_parameters=True)
    worker_url = make_url(settings.database_url_worker or "").set(database=name)
    worker = make_engine(worker_url.render_as_string(hide_password=False), 2)
    try:
        again = deletion.repeat(owner, settings)
        expired = deletion.expire(worker, settings)["candidates"]
        while deletion.finish(worker, settings):
            pass
    finally:
        owner.dispose()
        worker.dispose()
    return {"files_copied": copied, "deleted_again": again, "expired": expired}


def main() -> None:
    settings = get_settings()
    match sys.argv[1:]:
        case ["backup"]:
            print(backup(settings))
        case ["restore", folder, name]:
            print(restore(settings, ROOT / folder, name))
            print(f"Restored into {name}. Point the three DATABASE_URL_* in .env at it to use it.")
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
