"""JSON logging with a per-request `trace_id` and a PHI-safe rule.

PHI-safe rule: message text, document text and entity values are only ever passed to the logger in
`extra` under one of `CONTENT_KEYS`. The formatter drops those keys unless `LOG_CONTENT=true`.
Exception *messages* can echo input text, so they are treated as content too.
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="-")

CONTENT_KEYS = frozenset(
    {"content", "text", "query", "question", "answer", "prompt", "response", "snippet", "value", "entity_value"}
)
_STANDARD_ATTRS = frozenset(vars(logging.makeLogRecord({}))) | {"message", "asctime", "taskName"}


def new_trace_id() -> str:
    trace_id = uuid.uuid4().hex[:16]
    trace_id_var.set(trace_id)
    return trace_id


class JsonFormatter(logging.Formatter):
    def __init__(self, log_content: bool = False) -> None:
        super().__init__()
        self.log_content = log_content

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "trace_id": trace_id_var.get(),
        }
        for key, value in vars(record).items():
            if key in _STANDARD_ATTRS:
                continue
            if key in CONTENT_KEYS and not self.log_content:
                continue
            entry[key] = value
        if record.exc_info and record.exc_info[0] is not None:
            exc_type, exc, tb = record.exc_info
            entry["exc_type"] = exc_type.__name__
            entry["stack"] = [f"{f.filename}:{f.lineno} {f.name}" for f in traceback.extract_tb(tb)]
            if self.log_content:
                entry["exc_message"] = str(exc)
        return json.dumps(entry, default=str)


def setup_logging(log_content: bool = False, level: int = logging.INFO) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter(log_content))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for noisy in ("httpx", "httpcore", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Presidio warns about every recognizer for languages we do not load.
    logging.getLogger("presidio-analyzer").setLevel(logging.ERROR)
