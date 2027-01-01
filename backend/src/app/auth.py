"""Sign-in, sessions, CSRF and rate limits."""

import hashlib
import hmac
import secrets
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import Engine, delete, select

from app import deletion
from app.config import Settings
from app.db import set_local, tenant, transaction
from app.models import Org, User, UserSession

hasher = PasswordHasher()
# Checked when the email is unknown, so the reply takes as long as for a known one.
_DECOY = hasher.hash(secrets.token_urlsafe(16))
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


@dataclass(frozen=True)
class Caller:
    org_id: uuid.UUID
    user_id: uuid.UUID
    session_id: uuid.UUID
    email: str
    csrf_token: str
    demo_until: datetime | None = None


class RateLimiter:
    """Fixed one-minute windows in memory. One API process for now; see DECISIONS.md."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, int], int] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int) -> None:
        window = int(time.time() // 60)
        with self._lock:
            if len(self._counts) > 50_000:
                self._counts = {k: v for k, v in self._counts.items() if k[1] == window}
            count = self._counts.get((key, window), 0) + 1
            self._counts[(key, window)] = count
        if count > limit:
            raise HTTPException(
                429, "Too many requests. Wait a minute and try again.", {"Retry-After": "60"}
            )


def client_ip(request: Request) -> str:
    settings: Settings = request.app.state.settings
    if settings.trust_forwarded_for and (forwarded := request.headers.get("x-forwarded-for")):
        return forwarded.rsplit(",", 1)[-1].strip()
    return request.client.host if request.client else "unknown"


def cookie_name(settings: Settings) -> str:
    return "__Host-session" if settings.cookie_secure else "shortlist-session"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(engine: Engine, email: str, password: str, hours: int) -> tuple[str, Caller] | None:
    email = email.strip().lower()
    with transaction(engine) as session:
        set_local(session, "app.login_email", email)
        user = session.scalars(select(User).where(User.email == email)).first()
    try:
        hasher.verify(user.password_hash if user else _DECOY, password)
    except (VerificationError, InvalidHashError):
        return None
    if user is None:
        return None
    token = secrets.token_urlsafe(32)
    with tenant(engine, user.org_id) as session:
        session.execute(
            delete(UserSession).where(
                UserSession.org_id == user.org_id, UserSession.expires_at < datetime.now(UTC)
            )
        )
        row = UserSession(
            org_id=user.org_id,
            user_id=user.id,
            token_hash=_hash(token),
            csrf_token=secrets.token_urlsafe(32),
            expires_at=datetime.now(UTC) + timedelta(hours=hours),
        )
        session.add(row)
        session.flush()
        caller = Caller(user.org_id, user.id, row.id, user.email, row.csrf_token)
    return token, caller


def find_session(engine: Engine, token: str) -> Caller | None:
    hashed = _hash(token)
    with transaction(engine) as session:
        set_local(session, "app.session_hash", hashed)
        row = session.scalars(
            select(UserSession).where(
                UserSession.token_hash == hashed, UserSession.expires_at > datetime.now(UTC)
            )
        ).first()
        if row is None:
            return None
        set_local(session, "app.org_id", str(row.org_id))
        user = session.scalars(
            select(User).where(User.org_id == row.org_id, User.id == row.user_id)
        ).one()
        ends = session.scalar(select(Org.expires_at).where(Org.id == row.org_id))
        return Caller(row.org_id, user.id, row.id, user.email, row.csrf_token, ends)


def start_demo(engine: Engine, minutes: int) -> tuple[str, Caller]:
    """An organisation of its own, so a demo is closed off from everything else by the same rules
    as any other. It has one user without a password, and is deleted as a whole."""
    org_id, token = uuid.uuid4(), secrets.token_urlsafe(32)
    ends = datetime.now(UTC) + timedelta(minutes=minutes)
    with tenant(engine, org_id) as session:
        session.add(Org(id=org_id, name="Demo", expires_at=ends))
        session.flush()
        user = User(org_id=org_id, email=f"{org_id}@demo.invalid", password_hash="")
        session.add(user)
        session.flush()
        row = UserSession(
            org_id=org_id,
            user_id=user.id,
            token_hash=_hash(token),
            csrf_token=secrets.token_urlsafe(32),
            expires_at=ends,
        )
        session.add(row)
        session.flush()
        return token, Caller(org_id, user.id, row.id, user.email, row.csrf_token, ends)


def sign_out(engine: Engine, caller: Caller) -> None:
    with tenant(engine, caller.org_id) as session:
        if caller.demo_until:
            deletion.demo(session, caller.org_id)
            return
        session.execute(
            delete(UserSession).where(
                UserSession.org_id == caller.org_id, UserSession.id == caller.session_id
            )
        )


def check_origin(request: Request) -> None:
    """Browsers always send Origin on a state-changing request; another site cannot fake it."""
    if request.method not in SAFE_METHODS and not request.app.state.settings.origin_allowed(
        request.headers.get("origin")
    ):
        raise HTTPException(403, "This request did not come from the app.")


def require_caller(request: Request) -> Caller:
    """Every route except sign-in and the health checks depends on this."""
    state = request.app.state
    limiter: RateLimiter = state.limiter
    limiter.hit(f"ip:{client_ip(request)}", state.settings.requests_per_minute)
    token = request.cookies.get(cookie_name(state.settings))
    caller = find_session(state.engine, token) if token else None
    if caller is None:
        raise HTTPException(401, "Sign in to continue.")
    limiter.hit(f"session:{caller.session_id}", state.settings.session_requests_per_minute)
    check_origin(request)
    if request.method not in SAFE_METHODS and not hmac.compare_digest(
        request.headers.get("x-csrf-token", "").encode(), caller.csrf_token.encode()
    ):
        raise HTTPException(403, "The security token is missing or wrong. Reload the page.")
    return caller


SignedIn = Annotated[Caller, Depends(require_caller)]
