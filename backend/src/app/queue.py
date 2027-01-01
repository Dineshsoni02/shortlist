"""The task queue: a Postgres table, claimed with FOR UPDATE SKIP LOCKED and held by a lease.

A worker that dies stops renewing its lease, and the sweep returns the task to the queue.
Every write by a worker repeats "I still hold attempt N", so a worker that was presumed dead
and wakes up later cannot overwrite the result of its replacement."""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app import events
from app.db import tenant, transaction
from app.models import ProcessingTask
from app.states import Actor, Status, check


class LeaseLost(Exception):
    """Another worker owns this task now. Drop the work."""


@dataclass(frozen=True)
class Claim:
    task_id: uuid.UUID
    org_id: uuid.UUID
    file_id: uuid.UUID
    attempt: int
    worker_id: str


def _expired() -> Any:
    return (ProcessingTask.status == Status.RUNNING) & (
        ProcessingTask.lease_expires_at < func.now()
    )


def _held(item: Claim) -> Any:
    return (
        (ProcessingTask.id == item.task_id)
        & (ProcessingTask.status == Status.RUNNING)
        & (ProcessingTask.locked_by == item.worker_id)
        & (ProcessingTask.attempts == item.attempt)
    )


def claim(engine: Engine, worker_id: str, lease_seconds: float) -> Claim | None:
    with transaction(engine) as session:
        task = session.scalars(
            select(ProcessingTask)
            .where(ProcessingTask.status == Status.QUEUED, ProcessingTask.run_after <= func.now())
            .order_by(ProcessingTask.run_after, ProcessingTask.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if task is None:
            return None
        check(Status(task.status), Status.RUNNING, Actor.WORKER)
        attempt = task.attempts + 1
        session.execute(
            update(ProcessingTask)
            .where(ProcessingTask.id == task.id)
            .values(
                status=Status.RUNNING,
                attempts=attempt,
                locked_by=worker_id,
                lease_expires_at=func.now() + timedelta(seconds=lease_seconds),
                updated_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        return Claim(task.id, task.org_id, task.resume_file_id, attempt, worker_id)


def sweep(engine: Engine) -> int:
    """Recover tasks whose worker disappeared."""
    with transaction(engine) as session:
        stale = session.execute(
            select(ProcessingTask.id, ProcessingTask.org_id, ProcessingTask.resume_file_id)
            .where(_expired())
            .limit(100)
        ).all()
    recovered = 0
    for task_id, org_id, file_id in stale:
        with tenant(engine, org_id) as session:
            events.lock_file(session, file_id)
            task = session.scalars(
                select(ProcessingTask)
                .where(ProcessingTask.id == task_id, _expired())
                .with_for_update(skip_locked=True)
            ).first()
            if task is None:
                continue
            exhausted = task.attempts >= task.max_attempts
            to = Status.FAILED if exhausted else Status.QUEUED
            check(Status(task.status), to, Actor.REAPER)
            task.status = to
            task.stage = "stopped" if exhausted else "queued"
            task.reason = "Processing stopped unexpectedly several times." if exhausted else None
            task.progress = 100 if exhausted else 0
            task.locked_by = task.lease_expires_at = None
            task.updated_at = func.now()
            session.flush()
            events.emit(session, task)
            recovered += 1
    return recovered


def renew(engine: Engine, held: list[Claim], lease_seconds: float) -> None:
    for item in held:
        with transaction(engine) as session:
            session.execute(
                update(ProcessingTask)
                .where(_held(item))
                .values(lease_expires_at=func.now() + timedelta(seconds=lease_seconds))
                .execution_options(synchronize_session=False)
            )


def lock_held(session: Session, item: Claim) -> ProcessingTask:
    """Lock the file, then the task, and prove this worker still holds it."""
    events.lock_file(session, item.file_id)
    task = session.scalars(select(ProcessingTask).where(_held(item)).with_for_update()).first()
    if task is None:
        raise LeaseLost
    return task


def progress(engine: Engine, item: Claim, stage: str, percent: int) -> None:
    with tenant(engine, item.org_id) as session:
        task = lock_held(session, item)
        task.stage, task.progress, task.updated_at = stage, percent, func.now()
        session.flush()
        events.emit(session, task)


def finish(session: Session, item: Claim, to: Status, stage: str, reason: str | None) -> None:
    """Called inside the transaction that stores the results, so both happen or neither."""
    task = lock_held(session, item)
    check(Status(task.status), to, Actor.WORKER)
    task.status, task.stage, task.progress, task.reason = to, stage, 100, reason
    task.locked_by = task.lease_expires_at = None
    task.updated_at = func.now()
    session.flush()
    events.emit(session, task)


def retry_or_fail(engine: Engine, item: Claim, base_seconds: float) -> Status:
    """For unexpected errors only. A bad file is a result, not an error, and is not retried."""
    with tenant(engine, item.org_id) as session:
        task = lock_held(session, item)
        if task.attempts >= task.max_attempts:
            finish(session, item, Status.FAILED, "stopped", "Processing failed. Try again later.")
            return Status.FAILED
        check(Status(task.status), Status.QUEUED, Actor.WORKER)
        task.status, task.stage, task.progress = Status.QUEUED, "queued", 0
        task.locked_by = task.lease_expires_at = None
        task.run_after = func.now() + timedelta(seconds=base_seconds * 2 ** (task.attempts - 1))
        session.flush()
        events.emit(session, task)
        return Status.QUEUED
