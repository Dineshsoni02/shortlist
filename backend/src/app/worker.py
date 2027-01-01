"""The background worker. Run with: python -m app.worker"""

import os
import signal
import threading
import time
import uuid

from sqlalchemy import Engine, delete, func
from sqlalchemy.dialects.postgresql import insert

from app import deletion, pipeline, queue, scoring
from app.config import Settings, get_settings
from app.db import assert_safe_role, make_engine, transaction
from app.decisions import close_overdue
from app.logs import log, setup_logging
from app.models import WorkerHeartbeat
from app.parsing.sandbox import isolation


class Worker:
    def __init__(self, engine: Engine, settings: Settings) -> None:
        self.engine = engine
        self.settings = settings
        self.id = (
            f"worker-{os.getpid()}-{uuid.uuid4().hex[:8]}"  # no host name: it can hold a person's
        )
        self.stopping = threading.Event()
        self.held: dict[uuid.UUID, queue.Claim] = {}
        self.lock = threading.Lock()
        self.expired_at = self.swept_at = float("-inf")  # so both run at the first beat

    def run_one(self) -> bool:
        """Take one task if there is one. Returns whether it did."""
        item = queue.claim(self.engine, self.id, self.settings.lease_seconds)
        if item is None:
            return scoring.run_one(self.engine, self.settings)
        with self.lock:
            self.held[item.task_id] = item
        started = time.monotonic()
        extra = {
            "task_id": item.task_id,
            "org_id": item.org_id,
            "file_id": item.file_id,
            "attempt": item.attempt,
        }
        try:
            status, reason = pipeline.process(self.engine, item, self.settings)
            ms = round((time.monotonic() - started) * 1000)
            log.info("task finished", extra={**extra, "status": status, "reason": reason, "ms": ms})
        except queue.LeaseLost:
            log.warning("lease lost, work dropped", extra=extra)
        except Exception:
            log.exception("task crashed", extra=extra)
            try:
                queue.retry_or_fail(self.engine, item, self.settings.retry_base_seconds)
            except queue.LeaseLost:
                log.warning("lease lost, work dropped", extra=extra)
        finally:
            with self.lock:
                self.held.pop(item.task_id, None)
        return True

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                if not self.run_one():
                    self.stopping.wait(0.5)
            except Exception:  # the database went away: stay alive and try again
                log.exception("worker loop error")
                self.stopping.wait(2)

    def beat(self) -> None:
        with transaction(self.engine) as session:
            statement = insert(WorkerHeartbeat).values(worker_id=self.id, seen_at=func.now())
            session.execute(
                statement.on_conflict_do_update(
                    index_elements=["worker_id"], set_={"seen_at": func.now()}
                )
            )
        with self.lock:
            held = list(self.held.values())
        queue.renew(self.engine, held, self.settings.lease_seconds)
        queue.sweep(self.engine)
        close_overdue(self.engine)
        deletion.finish(self.engine, self.settings)
        now = time.monotonic()
        if now - self.expired_at >= 60:
            self.expired_at = now
            deletion.expire(self.engine, self.settings)
        if now - self.swept_at >= 3600:
            self.swept_at = now
            deletion.strays(self.engine)

    def run(self) -> None:
        threads = [
            threading.Thread(target=self._loop, name=f"task-{n}")
            for n in range(self.settings.worker_concurrency)
        ]
        self.beat()
        for thread in threads:
            thread.start()
        cut_off = "isolated" if isolation() else "limits only"
        log.info("worker started", extra={"worker_id": self.id, "parser": cut_off})
        interval = min(5.0, self.settings.lease_seconds / 4)
        while any(thread.is_alive() for thread in threads):
            # After a stop signal this keeps renewing until the running tasks finish.
            if self.stopping.is_set():
                time.sleep(0.2)
            else:
                self.stopping.wait(interval)
            try:
                self.beat()
            except Exception:
                log.exception("heartbeat failed")
        with transaction(self.engine) as session:
            session.execute(delete(WorkerHeartbeat).where(WorkerHeartbeat.worker_id == self.id))
        log.info("worker stopped", extra={"worker_id": self.id})


def main() -> None:
    setup_logging()
    settings = get_settings()
    if not settings.database_url_worker:
        raise SystemExit("DATABASE_URL_WORKER is required")
    if not (settings.models_dir / "cross-encoder/model.safetensors").exists():
        raise SystemExit(f"No ranking model in {settings.models_dir}. Run: make weights")
    engine = make_engine(settings.database_url_worker, settings.worker_concurrency + 2)
    assert_safe_role(engine)
    worker = Worker(engine, settings)
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: worker.stopping.set())
    worker.run()


if __name__ == "__main__":
    main()
