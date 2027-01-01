"""Encrypted file store on a configured directory. Object storage can replace it later."""

import os
import uuid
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
