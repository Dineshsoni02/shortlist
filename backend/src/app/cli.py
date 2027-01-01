"""Operator commands: python -m app.cli {bootstrap|migrate|seed}"""

import sys
import uuid
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.auth import hasher
from app.config import get_settings
from app.decisions import make_checkpoint_tables
from app.models import Org, User

BACKEND = Path(__file__).resolve().parents[2]


def bootstrap(owner_url: str, app_url: str, worker_url: str) -> None:
    """Create the two restricted login roles. Needs the owner; safe to repeat."""
    engine = create_engine(owner_url, hide_parameters=True)
    with engine.begin() as connection:
        for role, url in (("shortlist_app", app_url), ("shortlist_worker", worker_url)):
            exists = connection.scalar(
                text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
            )
            # DDL takes no bound parameters, so Postgres itself quotes the values.
            statement = connection.scalar(
                text(
                    "SELECT format('%s ROLE %I LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB "
                    "NOCREATEROLE PASSWORD %L', CAST(:verb AS text), CAST(:role AS text), "
                    "CAST(:password AS text))"
                ),
                {
                    "verb": "ALTER" if exists else "CREATE",
                    "role": role,
                    "password": make_url(url).password,
                },
            )
            connection.exec_driver_sql(str(statement).replace("%", "%%"))
    engine.dispose()


def alembic_config(owner_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["url"] = owner_url
    return config


def migrate(owner_url: str) -> None:
    command.upgrade(alembic_config(owner_url), "head")
    make_checkpoint_tables(owner_url)


def seed(owner_url: str, email: str, password: str) -> None:
    """One organisation with one recruiter, for local development. Safe to repeat."""
    engine = create_engine(owner_url, hide_parameters=True)
    with Session(engine) as session, session.begin():
        user = session.scalars(select(User).where(User.email == email)).first()
        if user is None:
            org = Org(id=uuid.uuid4(), name="Demo Recruiting (fictional)")
            session.add(org)
            session.flush()
            session.add(User(org_id=org.id, email=email, password_hash=hasher.hash(password)))
        else:
            user.password_hash = hasher.hash(password)
    engine.dispose()


def main() -> None:
    settings = get_settings()
    owner = settings.database_url_owner
    if not owner:
        raise SystemExit("DATABASE_URL_OWNER is required")
    match sys.argv[1:]:
        case ["bootstrap"]:
            if not (settings.database_url_app and settings.database_url_worker):
                raise SystemExit("DATABASE_URL_APP and DATABASE_URL_WORKER are required")
            bootstrap(owner, settings.database_url_app, settings.database_url_worker)
        case ["migrate"]:
            migrate(owner)
        case ["seed"]:
            if not (settings.seed_user_email and settings.seed_user_password):
                raise SystemExit("SEED_USER_EMAIL and SEED_USER_PASSWORD are required")
            seed(owner, settings.seed_user_email, settings.seed_user_password.get_secret_value())
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
