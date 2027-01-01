"""Tables. Every tenant row carries org_id; foreign keys include it, so a row can never
point at another organisation's row even if the code has a bug."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, ForeignKeyConstraint, Identity, Text, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.crypto import EncryptedText


class Base(DeclarativeBase):
    type_annotation_map = {  # noqa: RUF012
        datetime: TIMESTAMP(timezone=True),
        str: Text,
        dict[str, Any]: JSONB,
    }


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _now() -> Mapped[datetime]:
    return mapped_column(server_default=text("now()"))


class Org(Base):
    __tablename__ = "orgs"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str]
    created_at: Mapped[datetime] = _now()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"))
    email: Mapped[str]
    password_hash: Mapped[str]
    created_at: Mapped[datetime] = _now()


class UserSession(Base):
    __tablename__ = "sessions"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    token_hash: Mapped[str]
    csrf_token: Mapped[str]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = _now()
    __table_args__ = (ForeignKeyConstraint(["org_id", "user_id"], ["users.org_id", "users.id"]),)


class Job(Base):
    """A hiring job. Background work is ProcessingTask, to keep the two words apart."""

    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"))
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    title: Mapped[str]
    description: Mapped[str]
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = _now()


class Consent(Base):
    """The recruiter's statement that they may process these resumes. Not candidate consent."""

    __tablename__ = "consents"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    statement: Mapped[str]
    created_at: Mapped[datetime] = _now()


class ResumeFile(Base):
    """One distinct document per organisation, found by its hash."""

    __tablename__ = "resume_files"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orgs.id", ondelete="CASCADE"))
    sha256: Mapped[str]
    size_bytes: Mapped[int]
    kind: Mapped[str]
    storage_key: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = _now()


class Candidate(Base):
    """A document put forward for one hiring job."""

    __tablename__ = "candidates"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    job_id: Mapped[uuid.UUID]
    resume_file_id: Mapped[uuid.UUID]
    # People put their name in the file name, so it is personal data.
    filename: Mapped[str] = mapped_column(EncryptedText("candidates.filename"))
    created_at: Mapped[datetime] = _now()


class ProcessingTask(Base):
    __tablename__ = "processing_jobs"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    resume_file_id: Mapped[uuid.UUID]
    status: Mapped[str]
    stage: Mapped[str]
    progress: Mapped[int]
    attempts: Mapped[int]
    max_attempts: Mapped[int]
    run_after: Mapped[datetime]
    locked_by: Mapped[str | None]
    lease_expires_at: Mapped[datetime | None]
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = _now()


class JobEvent(Base):
    """Progress snapshots. The id is the Last-Event-ID of the event stream."""

    __tablename__ = "job_events"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    org_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    status: Mapped[str]
    stage: Mapped[str]
    progress: Mapped[int]
    reason: Mapped[str | None]
    created_at: Mapped[datetime] = _now()


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response: Mapped[dict[str, Any] | None]
    created_at: Mapped[datetime] = _now()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    org_id: Mapped[uuid.UUID]
    actor: Mapped[str]
    action: Mapped[str]
    subject_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _now()


class WorkerHeartbeat(Base):
    """Not tenant data: lets /readyz see whether a worker is alive."""

    __tablename__ = "worker_heartbeats"
    worker_id: Mapped[str] = mapped_column(primary_key=True)
    seen_at: Mapped[datetime]
