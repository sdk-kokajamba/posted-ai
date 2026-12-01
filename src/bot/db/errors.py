"""Translation of database errors into bot errors (see the spec chapters).

A repository catches ``SQLAlchemyError`` around its writes, describes the operation with an
``ErrorContext`` and raises ``translate_db_error(exc, ctx)``. Services validate input before
writing, so this mapping is a safety net against races.

Constraint names are the ones given by the models. PostgreSQL reports them directly. SQLite
reports named CHECK constraints but only the columns of UNIQUE ones, so those are looked up in
``_SQLITE_UNIQUE_NAMES``, and it does not name foreign keys at all (``SQLITE_FOREIGN_KEY``).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from bot.config import Limits
from bot.exceptions.autopost import AutoPostNameTakenError, AutoPostNotFoundError
from bot.exceptions.base import BotError, InternalError
from bot.exceptions.channel import (
    ChannelAlreadyExistsError,
    ChannelNameTakenError,
    ChannelNotFoundError,
)
from bot.exceptions.db import DatabaseError, UnmappedConstraintError
from bot.exceptions.post import PostMediaInvalidError, PostNotFoundError, PostTextEmptyError
from bot.exceptions.prompt import PromptNameTakenError, PromptNotFoundError, PromptTooLongError
from bot.exceptions.schedule import (
    ScheduleDayMaskError,
    ScheduleTimeFormatError,
    ScheduleWindowError,
)
from bot.exceptions.user import UserNotFoundError

type Operation = Literal["insert", "update", "delete"]
type Parent = Literal["user", "channel", "prompt", "autopost", "post"]

SQLITE_FOREIGN_KEY: Final = "fk"

_PG_CONSTRAINT = re.compile(r'constraint "(?P<name>[^"]+)"')
_SQLITE_UNIQUE = re.compile(r"UNIQUE constraint failed: (?P<columns>[^\n]+)")
_SQLITE_CHECK = re.compile(r"CHECK constraint failed: (?P<name>[A-Za-z_][A-Za-z0-9_]*)\s*$")
_SQLITE_FOREIGN_KEY = re.compile(r"FOREIGN KEY constraint failed")

_SQLITE_UNIQUE_NAMES: Final[dict[frozenset[str], str]] = {
    frozenset({"channels.user_id", "channels.tg_id"}): "uq_channels_user_tg",
    frozenset({"channels.user_id", "channels.name"}): "uq_channels_user_name",
    frozenset({"prompts.user_id", "prompts.name"}): "uq_prompts_user_name",
    frozenset(
        {"autoposts.user_id", "autoposts.channel_id", "autoposts.name"}
    ): "uq_autoposts_user_channel_name",
    frozenset({"posts.autopost_id", "posts.slot_date"}): "uq_posts_autopost_slot",
}

# The referenced table ends a foreign key name, e.g. ``fk_posts_channel_id_channels``.
_PARENT_BY_TABLE_SUFFIX: Final[tuple[tuple[str, Parent], ...]] = (
    ("_autoposts", "autopost"),
    ("_channels", "channel"),
    ("_prompts", "prompt"),
    ("_users", "user"),
    ("_posts", "post"),
)

_NOT_FOUND: Final[dict[Parent, Callable[[object], BotError]]] = {
    "user": UserNotFoundError,
    "channel": ChannelNotFoundError,
    "prompt": PromptNotFoundError,
    "autopost": AutoPostNotFoundError,
    "post": PostNotFoundError,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class ErrorContext:
    """What the repository knows about the failed operation.

    Only the fields that the violated constraint needs have to be filled in.
    """

    dialect: str
    operation: Operation = "insert"
    name: str | None = None  # channel, prompt or autopost name, for "name is taken"
    text_length: int | None = None  # for "prompt text is too long"
    content_type: str | None = None  # "text", "photo" or "video", for post content checks
    raw: str | None = None  # what the user typed, for time format errors
    parent: Parent | None = None  # the referenced row, when the database does not name the FK
    entity_id: int | None = None  # id of the missing row, for the log


def _need[T](value: T | None, field: str, constraint: str) -> T:
    if value is None:
        raise ValueError(f"ErrorContext.{field} is required to map {constraint}")
    return value


def _post_content_error(ctx: ErrorContext) -> BotError:
    content_type = _need(ctx.content_type, "content_type", "ck_posts_content_matches_type")
    return PostTextEmptyError() if content_type == "text" else PostMediaInvalidError()


def _duplicate_slot(ctx: ErrorContext) -> BotError:
    return InternalError("Duplicate post slot outside of create_for_slot")


_FACTORIES: Final[dict[str, Callable[[ErrorContext], BotError]]] = {
    "uq_channels_user_tg": lambda ctx: ChannelAlreadyExistsError(),
    "uq_channels_user_name": lambda ctx: ChannelNameTakenError(
        _need(ctx.name, "name", "uq_channels_user_name")
    ),
    "uq_prompts_user_name": lambda ctx: PromptNameTakenError(
        _need(ctx.name, "name", "uq_prompts_user_name")
    ),
    "uq_autoposts_user_channel_name": lambda ctx: AutoPostNameTakenError(
        _need(ctx.name, "name", "uq_autoposts_user_channel_name")
    ),
    "uq_posts_autopost_slot": _duplicate_slot,
    "ck_autoposts_day_mask_range": lambda ctx: ScheduleDayMaskError("day mask out of range"),
    "ck_autoposts_end_minute_differs_from_start": lambda ctx: ScheduleWindowError(
        "window start equals window end"
    ),
    "ck_autoposts_start_minute_range": lambda ctx: ScheduleTimeFormatError(ctx.raw or "—"),
    "ck_autoposts_end_minute_range": lambda ctx: ScheduleTimeFormatError(ctx.raw or "—"),
    "ck_posts_content_matches_type": _post_content_error,
    "ck_prompts_text_length": lambda ctx: PromptTooLongError(
        _need(ctx.text_length, "text_length", "ck_prompts_text_length"),
        Limits.PROMPT_MAX,
    ),
}


def extract_constraint_name(exc: IntegrityError, dialect: str) -> str | None:
    """Return the name of the violated constraint, or ``None`` if it cannot be determined."""
    original = exc.orig
    message = str(original)

    if dialect == "sqlite":
        if match := _SQLITE_UNIQUE.search(message):
            columns = frozenset(part.strip() for part in match["columns"].split(","))
            return _SQLITE_UNIQUE_NAMES.get(columns)
        if match := _SQLITE_CHECK.search(message):
            return match["name"]
        if _SQLITE_FOREIGN_KEY.search(message):
            return SQLITE_FOREIGN_KEY
        return None

    # PostgreSQL: drivers expose the name differently, the message always contains it.
    for holder in (original, getattr(original, "__cause__", None)):
        for source in (getattr(holder, "diag", None), holder):
            name = getattr(source, "constraint_name", None)
            if isinstance(name, str) and name:
                return name
    if match := _PG_CONSTRAINT.search(message):
        return match["name"]
    return None


def _parent_from_name(name: str) -> Parent | None:
    for suffix, kind in _PARENT_BY_TABLE_SUFFIX:
        if name.endswith(suffix):
            return kind
    return None


def _foreign_key_error(name: str, ctx: ErrorContext) -> BotError:
    if ctx.operation == "delete":
        return InternalError(f"Foreign key {name!r} violated on delete")
    parent = ctx.parent or _parent_from_name(name)
    if parent is None:
        return UnmappedConstraintError(f"Cannot tell the parent of foreign key {name!r}")
    return _NOT_FOUND[parent](ctx.entity_id if ctx.entity_id is not None else "")


def map_integrity_error(exc: IntegrityError, ctx: ErrorContext) -> BotError:
    """Translate an ``IntegrityError``; the original stays in ``__cause__``."""
    name = extract_constraint_name(exc, ctx.dialect)
    error: BotError
    if name is None:
        error = UnmappedConstraintError("Integrity error with an unknown constraint")
    elif name in _FACTORIES:
        error = _FACTORIES[name](ctx)
    elif name == SQLITE_FOREIGN_KEY or name.startswith("fk_"):
        error = _foreign_key_error(name, ctx)
    else:
        error = UnmappedConstraintError(f"Unmapped constraint {name!r}")
    error.__cause__ = exc
    return error


def translate_db_error(exc: SQLAlchemyError, ctx: ErrorContext) -> BotError:
    """Translate any ``SQLAlchemyError`` raised by a repository."""
    if isinstance(exc, IntegrityError):
        return map_integrity_error(exc, ctx)
    # The text of ``exc`` is not copied into the message: it may contain statement details.
    error = DatabaseError(f"Database error: {type(exc).__name__}")
    error.__cause__ = exc
    return error
