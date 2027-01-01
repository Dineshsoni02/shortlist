"""Encryption at rest (AES-256-GCM) for files and for personal text in the database."""

import base64
import os
from typing import Any

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import LargeBinary
from sqlalchemy.types import TypeDecorator

from app.config import get_settings

_VERSION = b"\x01"


def _cipher() -> AESGCM:
    return AESGCM(base64.b64decode(get_settings().file_encryption_key.get_secret_value()))


def encrypt(data: bytes, context: str) -> bytes:
    """`context` is authenticated, so a value copied to another place fails to decrypt."""
    nonce = os.urandom(12)
    return _VERSION + nonce + _cipher().encrypt(nonce, data, context.encode())


def decrypt(blob: bytes, context: str) -> bytes:
    if blob[:1] != _VERSION:
        raise ValueError("unknown encryption version")
    return _cipher().decrypt(blob[1:13], blob[13:], context.encode())


class EncryptedText(TypeDecorator[str]):
    """A text column stored encrypted. The database never sees the plain value."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, context: str) -> None:
        super().__init__()
        self.context = context

    def process_bind_param(self, value: str | None, dialect: Any) -> bytes | None:
        return None if value is None else encrypt(value.encode(), self.context)

    def process_result_value(self, value: bytes | None, dialect: Any) -> str | None:
        return None if value is None else decrypt(bytes(value), self.context).decode()
