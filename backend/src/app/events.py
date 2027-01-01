"""Progress events for one hiring job.

Event ids must become visible in order, or a reader that resumes "after id 7" could miss an
id 6 that commits late. An advisory lock per hiring job, held to the end of the transaction,
makes writers of the same stream take turns."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Candidate, JobEvent, ProcessingTask, ResumeFile


def lock_file(session: Session, file_id: uuid.UUID) -> None:
    """Uploads and the worker take this lock first, so a candidate added while its file is
    being finished never misses the final event."""
    session.execute(select(ResumeFile.id).where(ResumeFile.id == file_id).with_for_update())


def emit(session: Session, task: ProcessingTask, only: uuid.UUID | None = None) -> None:
    """Write the task's current state to the stream of every hiring job that uses the file."""
    query = select(Candidate.id, Candidate.job_id).where(
        Candidate.org_id == task.org_id, Candidate.resume_file_id == task.resume_file_id
    )
    if only:
        query = query.where(Candidate.id == only)
    for candidate_id, job_id in sorted(session.execute(query).all(), key=lambda row: row.job_id):
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(str(job_id), 0))))
        session.add(
            JobEvent(
                org_id=task.org_id,
                job_id=job_id,
                candidate_id=candidate_id,
                status=task.status,
                stage=task.stage,
                progress=task.progress,
                reason=task.reason,
            )
        )
        session.flush()
