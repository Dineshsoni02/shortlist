"""JSON logs on stdout. Only an allowlist of fields is written, so resume text, file names,
emails and phone numbers cannot slip in through a careless log call."""

import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

FIELDS = {
    "method", "path", "status", "ms", "org_id", "task_id", "file_id", "stage", "reason",
    "attempt", "worker_id", "model", "prompt_version", "tokens_in", "tokens_out", "cost_usd",
    "parser",
}  # fmt: skip


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "at": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname.lower(),
            "event": record.getMessage(),
        }
        if rid := request_id.get():
            entry["request_id"] = rid
        entry.update({k: v for k, v in record.__dict__.items() if k in FIELDS and v is not None})
        if record.exc_info and record.exc_info[0]:
            # The type and the stack, not the message: messages can quote user data.
            entry["error"] = record.exc_info[0].__name__
            frames = traceback.extract_tb(record.exc_info[2])
            entry["stack"] = [f"{f.filename.rsplit('/app/', 1)[-1]}:{f.lineno}" for f in frames]
        return json.dumps(entry, default=str)


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for noisy in ("uvicorn.access", "httpx", "httpx2", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


log = logging.getLogger("shortlist")
