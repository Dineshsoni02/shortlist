"""Database access. The tenant is set per transaction (SET LOCAL), never per connection,
so a pooled connection cannot carry one organisation's setting into another's request."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session


class UnsafeRole(RuntimeError):
    pass


def make_engine(url: str, pool_size: int = 10) -> Engine:
    return create_engine(
        url,
        pool_size=pool_size,
        max_overflow=pool_size,
        pool_pre_ping=True,
        hide_parameters=True,  # database errors must not print personal data
        connect_args={
            "connect_timeout": 5,
            "options": "-c timezone=utc -c statement_timeout=15000",
        },
    )


def set_local(session: Session, name: str, value: str) -> None:
    """`set_config(..., true)` is SET LOCAL with a bound parameter."""
    session.execute(text("SELECT set_config(:name, :value, true)"), {"name": name, "value": value})


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """A transaction with no tenant: row-level security hides every tenant row."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        yield session


@contextmanager
def tenant(engine: Engine, org_id: uuid.UUID) -> Iterator[Session]:
    with transaction(engine) as session:
        set_local(session, "app.org_id", str(org_id))
        yield session


def assert_safe_role(engine: Engine) -> None:
    """Refuse to start if row-level security would not apply to this connection."""
    with engine.connect() as connection:
        role = connection.execute(
            text(
                "SELECT r.rolname, r.rolsuper, r.rolbypassrls FROM pg_roles r "
                "WHERE r.rolname = current_user"
            )
        ).one()
        owned = connection.execute(
            text(
                "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') "
                "AND pg_has_role(current_user, c.relowner, 'MEMBER')"
            )
        ).scalar_one()
        unprotected = connection.execute(
            text(
                "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'org_id' "
                "WHERE n.nspname = 'public' AND c.relkind = 'r' "
                "AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
            )
        ).scalar_one()
    if role.rolsuper or role.rolbypassrls:
        raise UnsafeRole(f"database role {role.rolname} can bypass row-level security")
    if owned:
        raise UnsafeRole(f"database role {role.rolname} owns tables; use a non-owner role")
    if unprotected:
        raise UnsafeRole(f"{unprotected} tenant tables have no forced row-level security")
