"""Structured logging: context fields from ``contextvars``, text or JSON output.

Context fields (``user_id``, ``update_id``, ``job``, ``post_id``) are attached to every record
logged inside a :func:`log_context` block. Telegram bot tokens are masked in the final output.
Texts of posts and prompts and channel descriptions must never be passed to the logger.
"""

import json
import logging
import re
import sys
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Any, Final

CONTEXT_FIELDS: Final = ("user_id", "update_id", "job", "post_id")
REDACTED: Final = "<redacted>"

_HANDLER_NAME: Final = "postedai-console"
# Libraries that are too chatty at INFO/DEBUG (SQL statements, selector messages).
_QUIET_LOGGERS: Final = ("sqlalchemy.engine", "aiosqlite", "asyncio")
# ``<bot id>:<secret>``, also inside ``https://api.telegram.org/bot<token>/method``.
_TOKEN_PATTERN: Final = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")

_context: ContextVar[Mapping[str, Any]] = ContextVar(
    "log_context",
    default=MappingProxyType({}),
)


@contextmanager
def log_context(**fields: Any) -> Iterator[None]:
    """Attach ``fields`` to every log record emitted inside the ``with`` block.

    Nested blocks add to the outer ones. ``None`` values are ignored. Works with ``asyncio``:
    each task has its own copy of the context.
    """
    unknown = set(fields) - set(CONTEXT_FIELDS)
    if unknown:
        raise ValueError(f"Unknown log context fields: {sorted(unknown)}")
    present = {name: value for name, value in fields.items() if value is not None}
    token = _context.set({**_context.get(), **present})
    try:
        yield
    finally:
        _context.reset(token)


def get_log_context() -> dict[str, Any]:
    """Return a copy of the fields attached to the current context."""
    return dict(_context.get())


def redact(text: str) -> str:
    """Mask everything that looks like a Telegram bot token."""
    return _TOKEN_PATTERN.sub(REDACTED, text)


class _BaseFormatter(logging.Formatter):
    """Formats timestamps as ISO 8601 in UTC, like the rest of the application."""

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        moment = datetime.fromtimestamp(record.created, UTC)
        return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class TextFormatter(_BaseFormatter):
    """One human-readable line per record; context fields go in brackets after the message."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(name)s: %(message)s%(context)s")

    def format(self, record: logging.LogRecord) -> str:
        context = _context.get()
        fields = [f"{name}={context[name]}" for name in CONTEXT_FIELDS if name in context]
        # ``record.__dict__`` rather than an attribute: ``LogRecord`` has no ``context`` field.
        record.__dict__["context"] = f" [{' '.join(fields)}]" if fields else ""
        return redact(super().format(record))


class JsonFormatter(_BaseFormatter):
    """One JSON object per record, for log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        context = _context.get()
        payload.update({name: context[name] for name in CONTEXT_FIELDS if name in context})
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack"] = self.formatStack(record.stack_info)
        return redact(json.dumps(payload, ensure_ascii=False, default=str))


def setup(level: str = "INFO", *, json_logs: bool = False) -> None:
    """Configure the root logger. Safe to call more than once."""
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(JsonFormatter() if json_logs else TextFormatter())

    root = logging.getLogger()
    for existing in [h for h in root.handlers if h.get_name() == _HANDLER_NAME]:
        root.removeHandler(existing)
        existing.close()
    root.addHandler(handler)
    root.setLevel(level.upper())

    for name in _QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
