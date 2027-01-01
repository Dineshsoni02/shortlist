"""What happens to one uploaded file."""

from sqlalchemy import Engine

from app import queue, storage
from app.config import Settings
from app.db import tenant
from app.models import ResumeFile
from app.states import Status


def process(engine: Engine, item: queue.Claim, settings: Settings) -> tuple[Status, str | None]:
    """M0 skeleton: read the stored file back and finish. Parsing arrives in M1."""
    queue.progress(engine, item, "reading", 20)
    with tenant(engine, item.org_id) as session:
        key = session.get_one(ResumeFile, item.file_id).storage_key
    storage.load(key)
    with tenant(engine, item.org_id) as session:
        queue.finish(session, item, Status.SUCCEEDED, "stored", None)
    return Status.SUCCEEDED, None
