"""Encrypted file store on a configured directory. Object storage can replace it later."""

import os
import time
import uuid
from collections.abc import Container
from pathlib import Path

from app.config import get_settings
from app.crypto import decrypt, encrypt


def _path(key: uuid.UUID) -> Path:
    name = key.hex  # never derived from user input
    return get_settings().upload_dir / name[:2] / name


def save(data: bytes) -> uuid.UUID:
    key = uuid.uuid4()
    path = _path(key)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(".tmp")
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(encrypt(data, f"file:{key}"))
    temporary.replace(path)
    return key


def load(key: uuid.UUID) -> bytes:
    return decrypt(_path(key).read_bytes(), f"file:{key}")


def delete(key: uuid.UUID) -> None:
    _path(key).unlink(missing_ok=True)


def sweep(known: Container[uuid.UUID], older_than: float) -> int:
    """Remove files that are not known. Recent ones may belong to an upload still under way."""
    gone = 0
    for path in get_settings().upload_dir.glob("[0-9a-f][0-9a-f]/*"):
        if path.stat().st_mtime > time.time() - older_than:
            continue
        if path.suffix == ".tmp" or uuid.UUID(hex=path.name) not in known:
            path.unlink(missing_ok=True)
            gone += 1
    return gone
