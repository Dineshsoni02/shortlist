"""Scoring in the background, and the ranking made from stored scores."""

import re
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import Engine, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import tenant, transaction
from app.decisions import UNDECIDED
from app.logs import log
from app.models import (
    Candidate,
    Decision,
    Document,
    ExtractedField,
    Flag,
    PairScore,
    RequirementRow,
    ResumeSection,
    ScoringTask,
)
from app.pipeline import text_for_scoring
from app.ranking import score
from app.ranking.score import Cuts, Finding, Requirement, Scored


def enqueue(
    session: Session,
    org_id: uuid.UUID,
    *,
    file: uuid.UUID | None = None,
    job: uuid.UUID | None = None,
) -> int:
    """Queue every candidate of this file or this hiring job that a person has checked."""
    due = (
        select(Candidate.org_id, Candidate.id)
        .join(
            Document,
            (Document.org_id == Candidate.org_id)
            & (Document.resume_file_id == Candidate.resume_file_id),
        )
        .where(
            Candidate.org_id == org_id,
            Document.checked_at.is_not(None),
            select(RequirementRow.id)
            .where(RequirementRow.org_id == org_id, RequirementRow.job_id == Candidate.job_id)
            .exists(),
        )
    )
    if file:
        due = due.where(Candidate.resume_file_id == file)
    if job:
        due = due.where(Candidate.job_id == job)
    queued = session.scalars(
        insert(ScoringTask)
        .from_select(["org_id", "candidate_id"], due)
        .on_conflict_do_update(
            index_elements=["org_id", "candidate_id"],
            # Forgetting the claim makes a worker that is busy with the old list drop its result.
            set_={"claim": None, "attempts": 0, "run_after": func.now()},
        )
        .returning(ScoringTask.candidate_id)
    )
    return len(queued.all())


def hide(session: Session, org_id: uuid.UUID, file_id: uuid.UUID, phrases: Sequence[str]) -> int:
    """Black out what the automatic removal missed. Every character keeps its place, so stored
    positions stay right. Returns how many places were changed in the text."""
    words = [r"\s+".join(map(re.escape, p.split())) for p in phrases if p.strip()]
    if not words:
        return 0
    wanted = re.compile("|".join(sorted(words, key=len, reverse=True)), re.IGNORECASE)

    def black(text: str) -> tuple[str, int]:
        return wanted.subn(lambda m: re.sub(r"\S", "\u2588", m[0]), text)

    document = session.get_one(Document, (org_id, file_id), with_for_update=True)
    document.blind_text, count = black(document.blind_text)
    for field in session.scalars(
        select(ExtractedField).where(
            ExtractedField.org_id == org_id, ExtractedField.resume_file_id == file_id
        )
    ):
        field.value, _ = black(field.value)
    for flag in session.scalars(
        select(Flag).where(Flag.org_id == org_id, Flag.resume_file_id == file_id)
    ):
        flag.detail = flag.detail and black(flag.detail)[0]
    return count


def requirements_of(session: Session, org_id: uuid.UUID, job_id: uuid.UUID) -> list[Requirement]:
    rows = session.scalars(
        select(RequirementRow)
        .where(RequirementRow.org_id == org_id, RequirementRow.job_id == job_id)
        .order_by(RequirementRow.position)
    )
    return [Requirement(str(r.id), r.text, r.must, r.weight) for r in rows]


@dataclass(frozen=True)
class Claim:
    org_id: uuid.UUID
    candidate_id: uuid.UUID
    claim: uuid.UUID


def _claim(engine: Engine, settings: Settings) -> Claim | None:
    mine = uuid.uuid4()
    with transaction(engine) as session:
        task = session.execute(
            select(ScoringTask.org_id, ScoringTask.candidate_id)
            .where(
                ScoringTask.run_after <= func.now(), ScoringTask.attempts < settings.max_attempts
            )
            .order_by(ScoringTask.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if task is None:
            return None
        session.execute(
            update(ScoringTask)
            .where(ScoringTask.org_id == task.org_id, ScoringTask.candidate_id == task.candidate_id)
            .values(
                claim=mine,
                attempts=ScoringTask.attempts + 1,
                run_after=func.now() + timedelta(seconds=settings.scoring_seconds),
            )
            .execution_options(synchronize_session=False)
        )
        return Claim(task.org_id, task.candidate_id, mine)


def run_one(engine: Engine, settings: Settings) -> bool:
    """Score one candidate if one is waiting. Returns whether there was one."""
    item = _claim(engine, settings)
    if item is None:
        return False
    extra = {"org_id": item.org_id, "candidate_id": item.candidate_id}
    try:
        stored = _score(engine, settings, item)
        log.info("candidate scored" if stored else "scores dropped, list changed", extra=extra)
    except Exception:
        log.exception("scoring failed", extra=extra)
        with transaction(engine) as session:
            session.execute(
                update(ScoringTask)
                .where(ScoringTask.claim == item.claim)
                .values(run_after=func.now() + timedelta(seconds=settings.retry_base_seconds))
                .execution_options(synchronize_session=False)
            )
    return True


def _score(engine: Engine, settings: Settings, item: Claim) -> bool:
    from app.ranking import engine as models  # PyTorch, only where it is needed

    with tenant(engine, item.org_id) as session:
        candidate = session.get_one(Candidate, item.candidate_id)
        file = (item.org_id, candidate.resume_file_id)
        text = text_for_scoring(session, candidate.resume_file_id)
        sections = session.scalars(
            select(ResumeSection)
            .where(ResumeSection.org_id == file[0], ResumeSection.resume_file_id == file[1])
            .order_by(ResumeSection.position)
        ).all()
        roles = session.execute(
            select(ExtractedField.blind_start, ExtractedField.blind_end)
            .where(
                ExtractedField.org_id == file[0],
                ExtractedField.resume_file_id == file[1],
                ExtractedField.kind == "role",
            )
            .distinct()
        ).all()
        requirements = requirements_of(session, item.org_id, candidate.job_id)
    scorer = models.scorer(settings.models_dir, settings.scoring_model)
    found = models.score_resume(
        scorer,
        text,
        [(s.kind, s.blind_start, s.blind_end) for s in sections],
        [(start, end) for start, end in roles],
        requirements,
    )
    with tenant(engine, item.org_id) as session:
        mine = session.scalar(
            delete(ScoringTask)
            .where(
                ScoringTask.org_id == item.org_id,
                ScoringTask.candidate_id == item.candidate_id,
                ScoringTask.claim == item.claim,
            )
            .returning(ScoringTask.candidate_id)
        )
        if mine is None:
            return False
        session.execute(
            delete(PairScore).where(
                PairScore.org_id == item.org_id, PairScore.candidate_id == item.candidate_id
            )
        )
        session.add_all(
            PairScore(
                org_id=item.org_id,
                candidate_id=item.candidate_id,
                requirement_id=uuid.UUID(s.requirement),
                kind=s.kind,
                passage_start=s.start,
                passage_end=s.end,
                score=s.score,
                model_version=scorer.version,
            )
            for s in found
        )
    return True


@dataclass(frozen=True)
class Ranked:
    candidate_id: uuid.UUID
    number: int  # in order of arrival. File names often hold a person's name
    state: str  # ranked, needs_check, waiting, failed or unread
    total: float
    findings: list[Finding]
    model_version: str | None
    decision: str
    months: int
    months_approximate: bool


def ranking(
    session: Session, org_id: uuid.UUID, job_id: uuid.UUID, settings: Settings
) -> list[Ranked]:
    """Every candidate of the job, the best first, then those that have no scores yet."""
    requirements: Sequence[Requirement] = requirements_of(session, org_id, job_id)
    cuts = Cuts.load(settings.scoring_model)
    rows = session.execute(
        select(
            Candidate,
            Document.experience_months,
            Document.experience_approximate,
            Document.checked_at,
            ScoringTask.attempts,
            ScoringTask.run_after < func.now(),
        )
        .outerjoin(
            Document,
            (Document.org_id == Candidate.org_id)
            & (Document.resume_file_id == Candidate.resume_file_id),
        )
        .outerjoin(
            ScoringTask,
            (ScoringTask.org_id == Candidate.org_id) & (ScoringTask.candidate_id == Candidate.id),
        )
        .where(Candidate.org_id == org_id, Candidate.job_id == job_id)
        .order_by(Candidate.seq)
    ).all()
    pairs: dict[uuid.UUID, list[Scored]] = defaultdict(list)
    versions: dict[uuid.UUID, str] = {}
    for p in session.scalars(
        select(PairScore)
        .join(
            Candidate,
            (Candidate.org_id == PairScore.org_id) & (Candidate.id == PairScore.candidate_id),
        )
        .where(Candidate.org_id == org_id, Candidate.job_id == job_id)
    ):
        pairs[p.candidate_id].append(
            Scored(str(p.requirement_id), p.kind, p.passage_start, p.passage_end, p.score)
        )
        versions[p.candidate_id] = p.model_version
    decided: dict[uuid.UUID, str] = {
        d.candidate_id: d.status
        for d in session.execute(
            select(Decision.candidate_id, Decision.status)
            .join(
                Candidate,
                (Candidate.org_id == Decision.org_id) & (Candidate.id == Decision.candidate_id),
            )
            .where(Candidate.org_id == org_id, Candidate.job_id == job_id)
            .order_by(Decision.id)
        )
    }
    out = []
    for number, (candidate, months, approximate, checked_at, attempts, overdue) in enumerate(
        rows, 1
    ):
        found = score.best(pairs[candidate.id])
        if checked_at is None:
            state = "needs_check"
        elif attempts is not None:
            state = "failed" if attempts >= settings.max_attempts and overdue else "waiting"
        else:
            state = "ranked" if requirements else "waiting"
        ranked = state == "ranked"
        out.append(
            Ranked(
                candidate.id,
                number,
                state,
                round(score.total(requirements, {k: v.score for k, v in found.items()}), 4)
                if ranked
                else 0.0,
                [score.explain(r, found.get(r.id), cuts) for r in requirements] if ranked else [],
                versions.get(candidate.id),
                decided.get(candidate.id, UNDECIDED),
                months or 0,
                bool(approximate),
            )
        )
    return sorted(out, key=lambda r: (r.state != "ranked", -r.total))
