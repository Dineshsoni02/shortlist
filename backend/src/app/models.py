"""Tables. Every tenant row carries org_id; foreign keys include it, so a row can never
point at another organisation's row even if the code has a bug."""

import uuid
from datetime import date, datetime
from decimal import Decimal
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
    expires_at: Mapped[datetime | None]  # a demo: deleted with everything in it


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


class Document(Base):
    """What was read from one file. Both texts are personal data, so both are encrypted."""

    __tablename__ = "documents"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    resume_file_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    parser_version: Mapped[str]
    method: Mapped[str]  # "rules", or the model and prompt version
    pages: Mapped[int]
    text: Mapped[str] = mapped_column(EncryptedText("documents.text"))
    blind_text: Mapped[str] = mapped_column(EncryptedText("documents.blind_text"))
    needs_review: Mapped[bool]  # the code itself saw a reason for doubt
    checked_at: Mapped[datetime | None]  # a person confirmed the blind text
    checked_by: Mapped[uuid.UUID | None]
    experience_months: Mapped[int]
    experience_approximate: Mapped[bool]
    created_at: Mapped[datetime] = _now()


class ResumeSection(Base):
    __tablename__ = "resume_sections"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    resume_file_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    page: Mapped[int]
    blind_start: Mapped[int]
    blind_end: Mapped[int]


class ExtractedField(Base):
    """One value and the place it was read from, in the original and in the blind text."""

    __tablename__ = "extracted_fields"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    resume_file_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    item: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(primary_key=True)
    kind: Mapped[str]
    value: Mapped[str] = mapped_column(EncryptedText("extracted_fields.value"))
    page: Mapped[int]
    source_start: Mapped[int]
    source_end: Mapped[int]
    blind_start: Mapped[int]
    blind_end: Mapped[int]


class Flag(Base):
    __tablename__ = "flags"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    resume_file_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str]
    page: Mapped[int | None]
    detail: Mapped[str | None] = mapped_column(EncryptedText("flags.detail"))


class LlmUsage(Base):
    __tablename__ = "llm_usage"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(primary_key=True)
    usd: Mapped[Decimal]


class RequirementRow(Base):
    __tablename__ = "requirements"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    job_id: Mapped[uuid.UUID]
    position: Mapped[int]
    text: Mapped[str]
    must: Mapped[bool]
    weight: Mapped[float]


class ScoringTask(Base):
    __tablename__ = "scoring_tasks"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    claim: Mapped[uuid.UUID | None]
    attempts: Mapped[int]
    run_after: Mapped[datetime]


class PairScore(Base):
    """One requirement against one passage, with the model that said so."""

    __tablename__ = "pair_scores"
    org_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    candidate_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    requirement_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kind: Mapped[str]
    passage_start: Mapped[int] = mapped_column(primary_key=True)
    passage_end: Mapped[int]
    score: Mapped[float]
    model_version: Mapped[str]
    created_at: Mapped[datetime] = _now()


class Approval(Base):
    """A question to a person: may this candidate's status change like this?"""

    __tablename__ = "approvals"
    id: Mapped[uuid.UUID] = _id()
    org_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    thread_id: Mapped[uuid.UUID]
    new_status: Mapped[str]
    old_status: Mapped[str]
    args_hash: Mapped[str]
    status: Mapped[str] = mapped_column(server_default="pending")
    outcome: Mapped[str | None]
    reason: Mapped[str | None]
    requested_by: Mapped[uuid.UUID | None]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    created_at: Mapped[datetime] = _now()


class Decision(Base):
    """What a person decided. Only added to; the latest row is the candidate's status."""

    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    org_id: Mapped[uuid.UUID]
    candidate_id: Mapped[uuid.UUID]
    approval_id: Mapped[uuid.UUID]
    status: Mapped[str]
    decided_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _now()


class Deletion(Base):
    """Something that was deleted, until the worker has removed its file and logged it."""

    __tablename__ = "deletions"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    kind: Mapped[str]
    subject: Mapped[uuid.UUID]
    storage_key: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _now()
