"""Routes under /api. The organisation always comes from the session, never from the client."""

import asyncio
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import AsyncIterable
from datetime import datetime
from typing import Annotated, Any, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError, NoResultFound
from sqlalchemy.orm import Session

from app import auth, deletion, events, scoring, storage
from app.auth import Caller, SignedIn
from app.config import Settings
from app.db import tenant
from app.decisions import UNDECIDED, Decisions, NotPossible, Person, status_of
from app.filetype import sniff
from app.models import (
    Approval,
    AuditLog,
    Candidate,
    Consent,
    Decision,
    Document,
    ExtractedField,
    Flag,
    IdempotencyKey,
    Job,
    JobEvent,
    ProcessingTask,
    RequirementRow,
    ResumeFile,
    User,
)
from app.pipeline import FLAGS
from app.ranking.passages import MAX_REQUIREMENT
from app.ranking.requirements import suggest
from app.ranking.score import MUST, NICE
from app.states import Status

router = APIRouter()

ENTITLEMENT = "I am entitled to process the resumes I upload for this job."
IdemKey = Annotated[str, Header(alias="Idempotency-Key", min_length=8, max_length=200)]


class LoginIn(BaseModel):
    email: Annotated[str, Field(max_length=254)]
    password: Annotated[str, Field(max_length=200)]


class MeOut(BaseModel):
    email: str
    csrf_token: str
    demo_until: datetime | None = None


class AboutOut(BaseModel):
    retention_days: int
    demo: bool
    demo_minutes: int
    language_model: bool


class JobIn(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=20_000)] = ""
    entitled: bool


class JobOut(BaseModel):
    id: uuid.UUID
    title: str
    resumes: int = 0


class JobPage(BaseModel):
    items: list[JobOut]
    next: int | None


class ResumeOut(BaseModel):
    id: uuid.UUID
    filename: str
    status: str
    stage: str
    progress: int
    reason: str | None
    already_had: bool = False


class ResumePage(BaseModel):
    items: list[ResumeOut]
    next: int | None
    last_event_id: int


class FieldOut(BaseModel):
    item: int
    kind: str
    name: str
    value: str
    page: int
    start: int  # in blind_text
    end: int


class FlagOut(BaseModel):
    code: str
    message: str
    page: int | None
    detail: str | None


Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ConfirmIn(BaseModel):
    """The person has read the text. `hide` names what should not have been there."""

    hide: Annotated[list[Phrase], Field(max_length=50)] = []


class ConfirmOut(BaseModel):
    hidden: int


class RequirementIn(BaseModel):
    id: uuid.UUID | None = None  # none for a new one
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_REQUIREMENT)
    ]
    must: bool
    weight: Annotated[float | None, Field(ge=0, le=10)] = None


class RequirementsIn(BaseModel):
    items: Annotated[list[RequirementIn], Field(max_length=30)]


class RequirementOut(BaseModel):
    id: uuid.UUID | None
    text: str
    must: bool
    weight: float


class RequirementsOut(BaseModel):
    items: list[RequirementOut]
    suggested: list[RequirementOut]  # read from the job description; nothing uses them until saved


class EvidenceOut(BaseModel):
    kind: str
    start: int  # in blind_text
    end: int
    quote: str


class FindingOut(BaseModel):
    requirement_id: str
    requirement: str
    must: bool
    verified: bool
    reason: str
    evidence: EvidenceOut | None


class FileLink(BaseModel):
    url: str


class RankedOut(BaseModel):
    candidate_id: uuid.UUID
    number: int  # shown instead of the file name, which often holds a person's name
    state: str
    experience_months: int  # counted from the dates, whatever the model found
    experience_approximate: bool
    rank: int | None
    model_version: str | None
    decision: str
    gives_orders: bool  # text aimed at the software was recognised and left out
    findings: list[FindingOut]


class DecisionIn(BaseModel):
    status: Literal["shortlisted", "on_hold", "rejected", "undecided"]


class ApprovalOut(BaseModel):
    """`state` is pending until a person answers, then done, cancelled, expired or stopped."""

    id: uuid.UUID
    candidate_id: uuid.UUID
    new_status: str
    old_status: str
    state: str
    reason: str | None
    expires_at: datetime


class AnswerIn(BaseModel):
    approve: bool


class DecisionOut(BaseModel):
    status: str
    at: datetime
    by: str | None


class CandidateOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    status: str
    stage: str
    reason: str | None
    method: str | None = None
    pages: int | None = None
    needs_review: bool = False
    checked: bool = False  # a person confirmed the text below
    experience_months: int | None = None
    experience_approximate: bool = False
    blind_text: str | None = None
    fields: list[FieldOut] = []
    flags: list[FlagOut] = []
    number: int = 0
    decision: str = UNDECIDED
    history: list[DecisionOut] = []


def _engine(request: Request) -> Engine:
    engine: Engine = request.app.state.engine
    return engine


def _settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def _job_or_404(session: Session, caller: Caller, job_id: uuid.UUID) -> Job:
    job = session.scalars(select(Job).where(Job.org_id == caller.org_id, Job.id == job_id)).first()
    if job is None:
        raise HTTPException(404, "Not found.")
    return job


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def begin_idempotent(
    session: Session, caller: Caller, key: str, fingerprint: str
) -> dict[str, Any] | None:
    """Reserve the key, or return the first response. A second request that arrives while the
    first is still running waits on the unique index until the first commits."""
    reserved = session.execute(
        insert(IdempotencyKey)
        .values(org_id=caller.org_id, key=key, request_hash=fingerprint)
        .on_conflict_do_nothing()
        .returning(IdempotencyKey.key)
    ).first()
    if reserved:
        return None
    row = session.get_one(IdempotencyKey, (caller.org_id, key))
    if row.request_hash != fingerprint or row.response is None:
        raise HTTPException(422, "This idempotency key was already used for another request.")
    return row.response


def save_response(session: Session, caller: Caller, key: str, body: dict[str, Any]) -> None:
    session.get_one(IdempotencyKey, (caller.org_id, key)).response = body


def _audit(session: Session, caller: Caller, action: str, subject: uuid.UUID) -> None:
    # Core insert without RETURNING: the app role may append to this table but not read it.
    session.execute(
        insert(AuditLog)
        .inline()
        .values(
            org_id=caller.org_id, actor=f"user:{caller.user_id}", action=action, subject_id=subject
        )
    )


# Sign-in


def _set_cookie(response: Response, settings: Settings, token: str, seconds: int) -> None:
    response.set_cookie(
        auth.cookie_name(settings),
        token,
        max_age=seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response) -> MeOut:
    settings = _settings(request)
    auth.check_origin(request)
    email_key = hashlib.sha256(body.email.strip().lower().encode()).hexdigest()
    limiter: auth.RateLimiter = request.app.state.limiter
    limiter.hit(f"login-email:{email_key}", settings.login_per_minute)
    limiter.hit(f"login-ip:{auth.client_ip(request)}", settings.login_per_minute * 3)
    result = auth.sign_in(_engine(request), body.email, body.password, settings.session_hours)
    if result is None:
        raise HTTPException(401, "That email and password do not match.")
    token, caller = result
    _set_cookie(response, settings, token, settings.session_hours * 3600)
    return _me(caller)


def _me(caller: Caller) -> MeOut:
    return MeOut(
        email="" if caller.demo_until else caller.email,
        csrf_token=caller.csrf_token,
        demo_until=caller.demo_until,
    )


@router.get("/about")
def about(request: Request) -> AboutOut:
    """For the pages that anybody can read: what this installation promises."""
    settings = _settings(request)
    return AboutOut(
        retention_days=settings.retention_days,
        demo=settings.demo_enabled,
        demo_minutes=settings.demo_minutes,
        language_model=settings.llm_extraction,
    )


@router.post("/demo", status_code=201)
def start_demo(request: Request, response: Response) -> MeOut:
    """A short-lived organisation for a visitor. Nothing in it calls a paid service."""
    settings = _settings(request)
    if not settings.demo_enabled:
        raise HTTPException(404, "There is no demo here.")
    auth.check_origin(request)
    limiter: auth.RateLimiter = request.app.state.limiter
    try:
        limiter.hit(f"demo-ip:{auth.client_ip(request)}", settings.demo_per_minute)
        limiter.hit("demo", settings.demo_total_per_minute)
    except HTTPException:
        raise HTTPException(
            429, "The demo is busy. Please try again in a minute.", {"Retry-After": "60"}
        ) from None
    token, caller = auth.start_demo(_engine(request), settings.demo_minutes)
    _set_cookie(response, settings, token, settings.demo_minutes * 60)
    return _me(caller)


@router.post("/auth/logout", status_code=204)
def logout(caller: SignedIn, request: Request, response: Response) -> None:
    auth.sign_out(_engine(request), caller)
    response.delete_cookie(auth.cookie_name(_settings(request)), path="/")


@router.get("/auth/me")
def me(caller: SignedIn) -> MeOut:
    return _me(caller)


# Hiring jobs


@router.post("/jobs", status_code=201)
def create_job(body: JobIn, caller: SignedIn, request: Request, key: IdemKey) -> JobOut:
    if not body.entitled:
        raise HTTPException(422, "Confirm that you are entitled to process these resumes.")
    with tenant(_engine(request), caller.org_id) as session:
        fingerprint = _fingerprint("create_job", body.title, body.description)
        if earlier := begin_idempotent(session, caller, key, fingerprint):
            return JobOut.model_validate(earlier)
        if caller.demo_until and (session.scalar(select(func.count()).select_from(Job)) or 0) >= 3:
            raise HTTPException(429, "The demo takes 3 jobs. Thank you for trying it.")
        job = Job(
            org_id=caller.org_id,
            title=body.title,
            description=body.description,
            created_by=caller.user_id,
        )
        session.add(job)
        session.flush()
        session.add(
            Consent(
                org_id=caller.org_id,
                job_id=job.id,
                user_id=caller.user_id,
                statement=ENTITLEMENT,
            )
        )
        _audit(session, caller, "job.created", job.id)
        out = JobOut(id=job.id, title=job.title)
        save_response(session, caller, key, out.model_dump(mode="json"))
        return out


@router.get("/jobs")
def list_jobs(
    caller: SignedIn,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: int | None = None,
) -> JobPage:
    with tenant(_engine(request), caller.org_id) as session:
        count = (
            select(func.count())
            .select_from(Candidate)
            .where(Candidate.org_id == Job.org_id, Candidate.job_id == Job.id)
            .scalar_subquery()
        )
        query = select(Job, count).where(Job.org_id == caller.org_id)
        if before is not None:
            query = query.where(Job.seq < before)
        rows = session.execute(query.order_by(Job.seq.desc()).limit(limit + 1)).all()
        items = [JobOut(id=job.id, title=job.title, resumes=n) for job, n in rows[:limit]]
        return JobPage(items=items, next=rows[limit - 1][0].seq if len(rows) > limit else None)


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, caller: SignedIn, request: Request) -> JobOut:
    with tenant(_engine(request), caller.org_id) as session:
        job = _job_or_404(session, caller, job_id)
        return JobOut(id=job.id, title=job.title)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: uuid.UUID, caller: SignedIn, request: Request) -> None:
    """The job, its resumes, everything read from them, scores and decisions. For good."""
    with tenant(_engine(request), caller.org_id) as session:
        if not deletion.job(session, caller.org_id, job_id):
            raise HTTPException(404, "Not found.")
        _audit(session, caller, "job.deleted", job_id)


# Resumes


@router.delete("/candidates/{candidate_id}", status_code=204)
def delete_candidate(candidate_id: uuid.UUID, caller: SignedIn, request: Request) -> None:
    with tenant(_engine(request), caller.org_id) as session:
        if not deletion.candidates(session, caller.org_id, [candidate_id]):
            raise HTTPException(404, "Not found.")
        _audit(session, caller, "candidate.deleted", candidate_id)


def _sign(settings: Settings, caller: Caller, candidate_id: uuid.UUID, expires: int) -> str:
    """Bound to the candidate, the session and the time, so a copied link is worth nothing."""
    key = hmac.digest(
        settings.file_encryption_key.get_secret_value().encode(), b"file links", "sha256"
    )
    return hmac.digest(
        key, f"{candidate_id}:{caller.session_id}:{expires}".encode(), "sha256"
    ).hex()


@router.post("/candidates/{candidate_id}/file-link")
def file_link(candidate_id: uuid.UUID, caller: SignedIn, request: Request) -> FileLink:
    """The original shows name, photo and all else that is hidden elsewhere, so it is logged."""
    settings = _settings(request)
    with tenant(_engine(request), caller.org_id) as session:
        if session.get(Candidate, candidate_id) is None:
            raise HTTPException(404, "Not found.")
        _audit(session, caller, "resume.opened", candidate_id)
    expires = int(time.time()) + settings.link_seconds
    signature = _sign(settings, caller, candidate_id, expires)
    return FileLink(
        url=f"/api/candidates/{candidate_id}/file?expires={expires}&signature={signature}"
    )


@router.get("/candidates/{candidate_id}/file")
def original_file(
    candidate_id: uuid.UUID,
    caller: SignedIn,
    request: Request,
    expires: str = "",
    signature: str = "",
) -> Response:
    settings = _settings(request)
    with tenant(_engine(request), caller.org_id) as session:
        file = session.scalars(
            select(ResumeFile)
            .join(
                Candidate,
                (Candidate.org_id == ResumeFile.org_id)
                & (Candidate.resume_file_id == ResumeFile.id),
            )
            .where(ResumeFile.org_id == caller.org_id, Candidate.id == candidate_id)
        ).first()
        if file is None:
            raise HTTPException(404, "Not found.")
        key, kind = file.storage_key, file.kind
    limit = int(expires) if expires.isascii() and expires.isdigit() and len(expires) < 12 else 0
    right = hmac.compare_digest(
        signature.encode(), _sign(settings, caller, candidate_id, limit).encode()
    )
    if not right or limit < time.time():
        raise HTTPException(403, "This link has expired. Ask for the file again.")
    return Response(
        storage.load(key),
        media_type="application/octet-stream",  # saved, never opened inside this site
        headers={"Content-Disposition": f'attachment; filename="resume.{kind}"'},
    )


def _resume_out(candidate: Candidate, task: ProcessingTask, already_had: bool = False) -> ResumeOut:
    return ResumeOut(
        id=candidate.id,
        filename=candidate.filename,
        status=task.status,
        stage=task.stage,
        progress=task.progress,
        reason=task.reason,
        already_had=already_had,
    )


@router.post("/jobs/{job_id}/resumes", status_code=201)
async def upload_resume(
    job_id: uuid.UUID,
    caller: SignedIn,
    request: Request,
    key: IdemKey,
    x_filename: Annotated[str, Header(min_length=1, max_length=2000)],
) -> ResumeOut:
    """One file per request, sent as the raw body. So one bad file cannot fail the others,
    each upload has its own progress, and there is no multipart parser to attack. The name
    travels in a header because URLs end up in logs."""
    settings = _settings(request)
    request.app.state.limiter.hit(f"upload:{caller.session_id}", settings.upload_per_minute)
    data = await request.body()  # the Edge layer stops reading at the size limit
    filename = clean_filename(unquote(x_filename))
    try:
        return await run_in_threadpool(
            _store, _engine(request), settings, caller, job_id, key, filename, data
        )
    except (IntegrityError, NoResultFound):
        # The job or an earlier copy of the file was deleted at this very moment. Look again.
        return await run_in_threadpool(
            _store, _engine(request), settings, caller, job_id, key, filename, data
        )


def _check_demo(session: Session, settings: Settings, size: int) -> None:
    if size > settings.demo_max_bytes:
        raise HTTPException(
            413, f"The demo takes files up to {settings.demo_max_bytes // 1024**2} MB."
        )
    if (
        session.scalar(select(func.count()).select_from(Candidate)) or 0
    ) >= settings.demo_max_files:
        raise HTTPException(
            429, f"The demo takes {settings.demo_max_files} resumes. Thank you for trying it."
        )


def _store(
    engine: Engine,
    settings: Settings,
    caller: Caller,
    job_id: uuid.UUID,
    key: str,
    filename: str,
    data: bytes,
) -> ResumeOut:
    kind = sniff(data)
    if kind is None:
        raise HTTPException(415, "This is not a PDF or Word (.docx) file, whatever its name says.")
    digest = hashlib.sha256(data).hexdigest()
    org_id = caller.org_id
    saved: uuid.UUID | None = None
    try:
        with tenant(engine, org_id) as session:
            _job_or_404(session, caller, job_id)
            fingerprint = _fingerprint("upload", str(job_id), digest)
            if earlier := begin_idempotent(session, caller, key, fingerprint):
                return ResumeOut.model_validate(earlier | {"filename": filename})
            if caller.demo_until:
                _check_demo(session, settings, len(data))
            find_file = select(ResumeFile.id).where(
                ResumeFile.org_id == org_id, ResumeFile.sha256 == digest
            )
            file_id = session.scalar(find_file)
            already_had = file_id is not None
            if file_id is None:
                saved = storage.save(data)
                file_id = session.scalar(
                    insert(ResumeFile)
                    .values(
                        id=uuid.uuid4(),
                        org_id=org_id,
                        sha256=digest,
                        size_bytes=len(data),
                        kind=kind,
                        storage_key=saved,
                    )
                    .on_conflict_do_nothing()
                    .returning(ResumeFile.id)
                )
                if file_id is None:  # the same file arrived twice at once; the other one won
                    storage.delete(saved)
                    saved = None
                    already_had = True
                    file_id = session.scalars(find_file).one()
                else:
                    session.add(
                        ProcessingTask(
                            org_id=org_id,
                            resume_file_id=file_id,
                            status=Status.QUEUED,
                            stage="queued",
                            progress=0,
                            attempts=0,
                            max_attempts=settings.max_attempts,
                            run_after=func.now(),
                        )
                    )
                    session.flush()
            events.lock_file(session, file_id)
            task = session.scalars(
                select(ProcessingTask)
                .where(ProcessingTask.org_id == org_id, ProcessingTask.resume_file_id == file_id)
                .execution_options(populate_existing=True)
            ).one()
            new_id = session.scalar(
                insert(Candidate)
                .values(
                    id=uuid.uuid4(),
                    org_id=org_id,
                    job_id=job_id,
                    resume_file_id=file_id,
                    filename=filename,
                )
                .on_conflict_do_nothing()
                .returning(Candidate.id)
            )
            candidate = session.scalars(
                select(Candidate).where(
                    Candidate.org_id == org_id,
                    Candidate.job_id == job_id,
                    Candidate.resume_file_id == file_id,
                )
            ).one()
            if new_id:
                events.emit(session, task, only=new_id)
                _audit(session, caller, "resume.uploaded", new_id)
                scoring.enqueue(session, org_id, file=file_id, job=job_id)
            out = _resume_out(candidate, task, already_had)
            # The stored copy leaves the file name out: that table is not encrypted.
            save_response(session, caller, key, out.model_dump(mode="json") | {"filename": ""})
            return out
    except BaseException:
        if saved:
            storage.delete(saved)
        raise


def clean_filename(name: str) -> str:
    """For display only; the name is never used as a path."""
    base = name.replace("\\", "/").rsplit("/", 1)[-1]
    printable = "".join(c for c in base if c.isprintable()).strip()
    return printable[:200] or "unnamed file"


@router.get("/jobs/{job_id}/resumes")
def list_resumes(
    job_id: uuid.UUID,
    caller: SignedIn,
    request: Request,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    after: int = 0,
) -> ResumePage:
    with tenant(_engine(request), caller.org_id) as session:
        _job_or_404(session, caller, job_id)
        # Read the position first: an event that lands in between is replayed, never lost.
        last = session.scalar(
            select(func.coalesce(func.max(JobEvent.id), 0)).where(
                JobEvent.org_id == caller.org_id, JobEvent.job_id == job_id
            )
        )
        rows = session.execute(
            select(Candidate, ProcessingTask)
            .join(
                ProcessingTask,
                (ProcessingTask.org_id == Candidate.org_id)
                & (ProcessingTask.resume_file_id == Candidate.resume_file_id),
            )
            .where(
                Candidate.org_id == caller.org_id,
                Candidate.job_id == job_id,
                Candidate.seq > after,
            )
            .order_by(Candidate.seq)
            .limit(limit + 1)
        ).all()
        return ResumePage(
            items=[_resume_out(c, t) for c, t in rows[:limit]],
            next=rows[limit - 1][0].seq if len(rows) > limit else None,
            last_event_id=last or 0,
        )


@router.get("/candidates/{candidate_id}")
def get_candidate(candidate_id: uuid.UUID, caller: SignedIn, request: Request) -> CandidateOut:
    """What was read from one resume, in its blind form. The original text is not returned."""
    with tenant(_engine(request), caller.org_id) as session:
        row = session.execute(
            select(Candidate, ProcessingTask)
            .join(
                ProcessingTask,
                (ProcessingTask.org_id == Candidate.org_id)
                & (ProcessingTask.resume_file_id == Candidate.resume_file_id),
            )
            .where(Candidate.org_id == caller.org_id, Candidate.id == candidate_id)
        ).first()
        if row is None:
            raise HTTPException(404, "No such candidate.")
        candidate, task = row
        out = CandidateOut(
            id=candidate.id,
            job_id=candidate.job_id,
            status=task.status,
            stage=task.stage,
            reason=task.reason,
            number=session.scalar(
                select(func.count()).where(
                    Candidate.org_id == caller.org_id,
                    Candidate.job_id == candidate.job_id,
                    Candidate.seq <= candidate.seq,
                )
            )
            or 0,
            decision=status_of(session, caller.org_id, candidate_id),
            history=[
                DecisionOut(status=d.status, at=d.created_at, by=email)
                for d, email in session.execute(
                    select(Decision, User.email)
                    .outerjoin(
                        User, (User.org_id == Decision.org_id) & (User.id == Decision.decided_by)
                    )
                    .where(Decision.org_id == caller.org_id, Decision.candidate_id == candidate_id)
                    .order_by(Decision.id.desc())
                )
            ],
        )
        key = (caller.org_id, candidate.resume_file_id)
        if (document := session.get(Document, key)) is None:
            return out
        fields = session.scalars(
            select(ExtractedField)
            .where(ExtractedField.org_id == key[0], ExtractedField.resume_file_id == key[1])
            .order_by(ExtractedField.item, ExtractedField.name)
        )
        flags = session.scalars(
            select(Flag)
            .where(Flag.org_id == key[0], Flag.resume_file_id == key[1])
            .order_by(Flag.position)
        )
        return out.model_copy(
            update={
                "method": document.method,
                "pages": document.pages,
                "needs_review": document.needs_review,
                "checked": document.checked_at is not None,
                "experience_months": document.experience_months,
                "experience_approximate": document.experience_approximate,
                "blind_text": document.blind_text,
                "fields": [
                    FieldOut(
                        item=f.item,
                        kind=f.kind,
                        name=f.name,
                        value=f.value,
                        page=f.page,
                        start=f.blind_start,
                        end=f.blind_end,
                    )
                    for f in fields
                ],
                "flags": [
                    FlagOut(
                        code=f.code, message=FLAGS.get(f.code, f.code), page=f.page, detail=f.detail
                    )
                    for f in flags
                ],
            }
        )


@router.post("/candidates/{candidate_id}/confirm")
def confirm(
    candidate_id: uuid.UUID, body: ConfirmIn, caller: SignedIn, request: Request
) -> ConfirmOut:
    """A person says that the text shows nothing personal. Until then it cannot be scored."""
    with tenant(_engine(request), caller.org_id) as session:
        candidate = session.get(Candidate, candidate_id)
        if candidate is None:
            raise HTTPException(404, "No such candidate.")
        key = (caller.org_id, candidate.resume_file_id)
        document = session.get(Document, key, with_for_update=True)
        if document is None:
            raise HTTPException(409, "This file has not been read, so there is nothing to confirm.")
        hidden = scoring.hide(session, *key, body.hide)
        document.checked_at, document.checked_by = func.now(), caller.user_id
        session.flush()
        scoring.enqueue(session, caller.org_id, file=candidate.resume_file_id)
        _audit(session, caller, "resume.checked", candidate_id)
        return ConfirmOut(hidden=hidden)


# Requirements and ranking


def _requirements_out(session: Session, caller: Caller, job: Job) -> RequirementsOut:
    saved = scoring.requirements_of(session, caller.org_id, job.id)
    return RequirementsOut(
        items=[
            RequirementOut(id=uuid.UUID(r.id), text=r.text, must=r.must, weight=r.weight)
            for r in saved
        ],
        suggested=[
            RequirementOut(id=None, text=s.text, must=s.must, weight=MUST if s.must else NICE)
            for s in suggest(job.description)
        ],
    )


@router.get("/jobs/{job_id}/requirements")
def get_requirements(job_id: uuid.UUID, caller: SignedIn, request: Request) -> RequirementsOut:
    with tenant(_engine(request), caller.org_id) as session:
        return _requirements_out(session, caller, _job_or_404(session, caller, job_id))


@router.put("/jobs/{job_id}/requirements")
def put_requirements(
    job_id: uuid.UUID, body: RequirementsIn, caller: SignedIn, request: Request
) -> RequirementsOut:
    """The whole list. New wording is scored in the background; a changed weight, a changed
    must-have mark, a new order or a removal only changes the arithmetic."""
    with tenant(_engine(request), caller.org_id) as session:
        job = _job_or_404(session, caller, job_id)
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(job_id), 1))))
        old = {
            r.id: r
            for r in session.scalars(
                select(RequirementRow).where(
                    RequirementRow.org_id == caller.org_id, RequirementRow.job_id == job_id
                )
            )
        }
        sent = [r.id for r in body.items if r.id]
        if len(set(sent)) != len(sent) or not old.keys() >= set(sent):
            raise HTTPException(409, "The list was changed meanwhile. Load it again.")
        fresh = False
        for position, item in enumerate(body.items):
            weight = item.weight if item.weight is not None else (MUST if item.must else NICE)
            row = old.get(item.id) if item.id else None
            if row and row.text == item.text:
                old.pop(row.id)
                row.position, row.must, row.weight = position, item.must, weight
                continue
            fresh = True  # other words are another requirement: the old scores do not apply
            session.add(
                RequirementRow(
                    org_id=caller.org_id,
                    job_id=job_id,
                    position=position,
                    text=item.text,
                    must=item.must,
                    weight=weight,
                )
            )
        for row in old.values():
            session.delete(row)
        session.flush()
        if fresh:
            scoring.enqueue(session, caller.org_id, job=job_id)
        _audit(session, caller, "requirements.saved", job_id)
        return _requirements_out(session, caller, job)


@router.get("/jobs/{job_id}/ranking")
def get_ranking(job_id: uuid.UUID, caller: SignedIn, request: Request) -> list[RankedOut]:
    """An aid for a person. Nobody is left out: resumes without scores come last, with why."""
    with tenant(_engine(request), caller.org_id) as session:
        _job_or_404(session, caller, job_id)
        rows = scoring.ranking(session, caller.org_id, job_id, _settings(request))
        texts = {
            candidate: text
            for candidate, text in session.execute(
                select(Candidate.id, Document.blind_text)
                .join(
                    Document,
                    (Document.org_id == Candidate.org_id)
                    & (Document.resume_file_id == Candidate.resume_file_id),
                )
                .where(Candidate.org_id == caller.org_id, Candidate.job_id == job_id)
            )
        }
        ordered = set(
            session.scalars(
                select(Candidate.id)
                .join(
                    Flag,
                    (Flag.org_id == Candidate.org_id)
                    & (Flag.resume_file_id == Candidate.resume_file_id),
                )
                .where(
                    Candidate.org_id == caller.org_id,
                    Candidate.job_id == job_id,
                    Flag.code == "gives_orders",
                )
            )
        )
        return [
            RankedOut(
                candidate_id=row.candidate_id,
                number=row.number,
                experience_months=row.months,
                experience_approximate=row.months_approximate,
                state=row.state,
                rank=place if row.state == "ranked" else None,
                model_version=row.model_version,
                decision=row.decision,
                gives_orders=row.candidate_id in ordered,
                findings=[
                    FindingOut(
                        requirement_id=f.requirement.id,
                        requirement=f.requirement.text,
                        must=f.requirement.must,
                        verified=f.verified,
                        reason=f.reason,
                        evidence=EvidenceOut(
                            kind=f.evidence.kind,
                            start=f.evidence.start,
                            end=f.evidence.end,
                            quote=texts[row.candidate_id][f.evidence.start : f.evidence.end],
                        )
                        if f.evidence
                        else None,
                    )
                    for f in row.findings
                ],
            )
            for place, row in enumerate(rows, 1)
        ]


# Decisions: first asked for, then confirmed. See decisions.py.


def _approval_out(row: Approval) -> ApprovalOut:
    return ApprovalOut(
        id=row.id,
        candidate_id=row.candidate_id,
        new_status=row.new_status,
        old_status=row.old_status,
        state=row.outcome or row.status,
        reason=row.reason,
        expires_at=row.expires_at,
    )


@router.post("/candidates/{candidate_id}/decision", status_code=201)
def ask_decision(
    candidate_id: uuid.UUID, body: DecisionIn, caller: SignedIn, request: Request, key: IdemKey
) -> ApprovalOut:
    """Changes nothing yet. The reply says what would change; a person confirms it next."""
    decisions: Decisions = request.app.state.decisions
    with tenant(_engine(request), caller.org_id) as session:
        fingerprint = _fingerprint("decision", str(candidate_id), body.status)
        if earlier := begin_idempotent(session, caller, key, fingerprint):
            return ApprovalOut.model_validate(earlier)
        if session.get(Candidate, candidate_id) is None:
            raise HTTPException(404, "No such candidate.")
        try:
            row = decisions.request(
                Person(caller.org_id, caller.user_id), candidate_id, body.status
            )
        except NotPossible as problem:
            raise HTTPException(409, str(problem)) from None
        out = _approval_out(row)
        save_response(session, caller, key, out.model_dump(mode="json"))
        return out


@router.post("/approvals/{approval_id}")
def answer_approval(
    approval_id: uuid.UUID, body: AnswerIn, caller: SignedIn, request: Request
) -> ApprovalOut:
    """Safe to repeat: the first answer counts, and every later one gets the same result."""
    decisions: Decisions = request.app.state.decisions
    row = decisions.answer(Person(caller.org_id, caller.user_id), approval_id, body.approve)
    if row is None:
        raise HTTPException(404, "There is no such question. The resume may have been deleted.")
    return _approval_out(row)


# Progress stream

POLL_SECONDS = 0.5
STREAM_SECONDS = 300  # then the browser reconnects, which checks the session again


def _owned_job(job_id: uuid.UUID, caller: SignedIn, request: Request) -> None:
    """A dependency, because a stream has already answered 200 by the time its body runs."""
    with tenant(_engine(request), caller.org_id) as session:
        _job_or_404(session, caller, job_id)


@router.get(
    "/jobs/{job_id}/events",
    response_class=EventSourceResponse,
    dependencies=[Depends(_owned_job)],
)
async def job_events(
    job_id: uuid.UUID,
    caller: SignedIn,
    request: Request,
    after: int = 0,
    last_event_id: Annotated[int | None, Header()] = None,
) -> AsyncIterable[ServerSentEvent]:
    engine = _engine(request)
    position = last_event_id if last_event_id is not None else after
    token = request.cookies.get(auth.cookie_name(_settings(request)), "")
    yield ServerSentEvent(comment="connected", retry=1000)
    started = checked = time.monotonic()
    while time.monotonic() - started < STREAM_SECONDS:
        if time.monotonic() - checked > 15:  # signed out elsewhere: stop sending
            if await run_in_threadpool(auth.find_session, engine, token) is None:
                return
            checked = time.monotonic()
        rows = await run_in_threadpool(_events_after, engine, caller, job_id, position)
        for row in rows:
            position = row.id
            yield ServerSentEvent(
                event="progress",
                id=str(row.id),
                data={
                    "id": str(row.candidate_id),
                    "status": row.status,
                    "stage": row.stage,
                    "progress": row.progress,
                    "reason": row.reason,
                },
            )
        if not rows:
            await asyncio.sleep(POLL_SECONDS)


def _events_after(
    engine: Engine, caller: Caller, job_id: uuid.UUID, position: int
) -> list[JobEvent]:
    with tenant(engine, caller.org_id) as session:
        query = (
            select(JobEvent)
            .where(
                JobEvent.org_id == caller.org_id,
                JobEvent.job_id == job_id,
                JobEvent.id > position,
            )
            .order_by(JobEvent.id)
            .limit(200)
        )
        return list(session.scalars(query))
