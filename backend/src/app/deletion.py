"""Deleting for good, by a person or because time is up.

Rows go in one transaction, with everything that hangs on them (foreign keys) and with paused
decisions (a trigger). Files cannot be part of a transaction, so a trigger notes them, and the
worker removes them within seconds and writes the deletion log. After a restore from a backup
the log is applied again, so nothing that was deleted comes back."""

import json
import os
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine, delete, select, text
from sqlalchemy.orm import Session

from app import events, storage
from app.config import Settings
from app.db import tenant, transaction
from app.logs import log
from app.models import (
    Candidate,
    Deletion,
    IdempotencyKey,
    Job,
    Org,
    ResumeFile,
    UserSession,
)


def candidates(session: Session, org_id: uuid.UUID, ids: Collection[uuid.UUID]) -> int:
    """Delete these, and each file that no other job still uses."""
    mine = (Candidate.org_id == org_id) & Candidate.id.in_(ids)
    files = set(session.scalars(select(Candidate.resume_file_id).where(mine)))
    for file_id in sorted(files):  # the same order as everybody, so nobody waits in a circle
        events.lock_file(session, file_id)
    gone = session.scalars(delete(Candidate).where(mine).returning(Candidate.id)).all()
    used = select(Candidate.resume_file_id).where(Candidate.org_id == org_id)
    session.execute(
        delete(ResumeFile).where(
            ResumeFile.org_id == org_id, ResumeFile.id.in_(files), ResumeFile.id.not_in(used)
        )
    )
    # Saved replies name the candidate by id.
    for name in ("id", "candidate_id"):
        session.execute(
            delete(IdempotencyKey).where(
                IdempotencyKey.org_id == org_id,
                IdempotencyKey.response[name].astext.in_([str(i) for i in gone]),
            )
        )
    return len(gone)


def job(session: Session, org_id: uuid.UUID, job_id: uuid.UUID) -> bool:
    """The lock makes an upload that is under way wait, and then fail, instead of leaving a file."""
    found = session.scalar(
        select(Job.id).where(Job.org_id == org_id, Job.id == job_id).with_for_update()
    )
    if found is None:
        return False
    of_job = select(Candidate.id).where(Candidate.org_id == org_id, Candidate.job_id == job_id)
    candidates(session, org_id, session.scalars(of_job).all())
    session.execute(delete(Job).where(Job.org_id == org_id, Job.id == job_id))
    session.execute(
        delete(IdempotencyKey).where(
            IdempotencyKey.org_id == org_id, IdempotencyKey.response["id"].astext == str(job_id)
        )
    )
    return True


def demo(session: Session, org_id: uuid.UUID) -> None:
    """A whole demo. The database refuses this for any other organisation. Jobs go first, because
    they and the statements made for them refer to the user."""
    session.execute(delete(Job).where(Job.org_id == org_id))
    session.execute(delete(Org).where(Org.id == org_id))


def expire(engine: Engine, settings: Settings) -> dict[str, int]:
    """Whatever is older than the retention period, in every organisation."""
    done = {"demos": 0, "candidates": 0}
    with transaction(engine) as session:
        orgs = session.execute(select(Org.id, Org.expires_at)).all()
    now = datetime.now(UTC)
    for org_id, ends in orgs:
        with tenant(engine, org_id) as session:
            if ends is not None and ends <= now:
                demo(session, org_id)
                done["demos"] += 1
                continue
            limit = now - timedelta(days=settings.retention_days)
            old = session.scalars(
                select(Candidate.id).where(Candidate.org_id == org_id, Candidate.created_at < limit)
            ).all()
            if old:
                done["candidates"] += candidates(session, org_id, old)
            session.execute(
                delete(UserSession).where(
                    UserSession.org_id == org_id, UserSession.expires_at < now
                )
            )
            session.execute(
                delete(IdempotencyKey).where(
                    IdempotencyKey.org_id == org_id,
                    IdempotencyKey.created_at < now - timedelta(days=1),
                )
            )
    if any(done.values()):
        log.info("retention", extra=done)
    return done


def finish(engine: Engine, settings: Settings) -> int:
    """Remove the files of deleted rows, and write the deletion log. Repeating it does no harm."""
    with transaction(engine) as session:
        rows = session.scalars(
            select(Deletion).order_by(Deletion.id).limit(500).with_for_update(skip_locked=True)
        ).all()
        if not rows:
            return 0
        for row in rows:
            if row.storage_key:
                storage.delete(row.storage_key)
        path = log_file(settings)
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600), "a") as out:
            for row in rows:
                line = {"kind": row.kind, "id": str(row.subject), "at": row.created_at.isoformat()}
                out.write(json.dumps(line) + "\n")
            out.flush()
            os.fsync(out.fileno())
        session.execute(delete(Deletion).where(Deletion.id.in_([r.id for r in rows])))
        return len(rows)


def log_file(settings: Settings) -> Path:
    return settings.deletion_log or settings.upload_dir / "deletions.log"


def repeat(owner: Engine, settings: Settings) -> int:
    """After a restore: delete again what the log names. Runs as the owner of the database."""
    path = log_file(settings)
    wanted: dict[str, list[str]] = {}
    for line in path.read_text().splitlines() if path.exists() else []:
        row = json.loads(line)
        wanted.setdefault(row["kind"], []).append(row["id"])
    gone = 0
    with owner.begin() as connection:
        orgs = connection.execute(text("SELECT id FROM orgs")).scalars().all()
        for kind in ("orgs", "jobs", "candidates", "resume_files"):
            for org_id in orgs:  # the owner is bound to one organisation at a time as well
                connection.execute(
                    text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)}
                )
                gone += connection.execute(
                    text(f"DELETE FROM {kind} WHERE id = ANY(CAST(:ids AS uuid[]))"),  # noqa: S608
                    {"ids": wanted.get(kind, [])},
                ).rowcount
    return gone


def strays(engine: Engine) -> int:
    """Files on disk that no row knows: left by an upload that was cut off. If the database knows
    no file at all, it is more likely the wrong database, and nothing is touched."""
    known = known_keys(engine)
    return storage.sweep(known, older_than=3600) if known else 0


def known_keys(engine: Engine) -> set[uuid.UUID]:
    with transaction(engine) as session:
        orgs = session.scalars(select(Org.id)).all()
    keys: set[uuid.UUID] = set()
    for org_id in orgs:
        with tenant(engine, org_id) as session:
            keys |= set(session.scalars(select(ResumeFile.storage_key)))
    with transaction(engine) as session:
        keys |= set(
            session.scalars(select(Deletion.storage_key).where(Deletion.storage_key.is_not(None)))
        )
    return keys
