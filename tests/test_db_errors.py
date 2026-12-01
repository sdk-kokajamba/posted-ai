"""Tests for the translation of database errors into bot errors."""

from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from bot.db.engine import create_session_factory
from bot.db.errors import (
    SQLITE_FOREIGN_KEY,
    ErrorContext,
    extract_constraint_name,
    map_integrity_error,
    translate_db_error,
)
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


class PgDiag:
    def __init__(self, constraint_name: str | None) -> None:
        self.constraint_name = constraint_name


class PgOriginal(Exception):  # noqa: N818
    """Stands in for a PostgreSQL driver error."""

    def __init__(self, message: str, constraint_name: str | None = None) -> None:
        super().__init__(message)
        self.diag = PgDiag(constraint_name)


def integrity_error(original: BaseException) -> IntegrityError:
    return IntegrityError("INSERT ...", {}, original)


def postgres(name: str, kind: str = "unique") -> IntegrityError:
    message = f'violates {kind} constraint "{name}"'
    return integrity_error(PgOriginal(message, name))


def sqlite(message: str) -> IntegrityError:
    return integrity_error(Exception(message))


def pg_ctx(**fields: Any) -> ErrorContext:
    return ErrorContext(dialect="postgresql", **fields)


def sqlite_ctx(**fields: Any) -> ErrorContext:
    return ErrorContext(dialect="sqlite", **fields)


def test_postgres_name_is_read_from_the_diagnostics() -> None:
    assert extract_constraint_name(postgres("uq_channels_user_name"), "postgresql") == (
        "uq_channels_user_name"
    )


def test_postgres_name_is_read_from_the_cause_of_the_driver_error() -> None:
    driver_error = PgOriginal("driver", "ck_prompts_text_length")
    wrapper = Exception("wrapped")
    wrapper.__cause__ = driver_error

    assert extract_constraint_name(integrity_error(wrapper), "postgresql") == (
        "ck_prompts_text_length"
    )


def test_postgres_name_falls_back_to_the_message() -> None:
    error = integrity_error(
        Exception('duplicate key value violates unique constraint "uq_prompts_user_name"')
    )

    assert extract_constraint_name(error, "postgresql") == "uq_prompts_user_name"


def test_postgres_error_without_a_name() -> None:
    assert extract_constraint_name(integrity_error(Exception("boom")), "postgresql") is None


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("UNIQUE constraint failed: channels.user_id, channels.tg_id", "uq_channels_user_tg"),
        ("UNIQUE constraint failed: channels.name, channels.user_id", "uq_channels_user_name"),
        ("UNIQUE constraint failed: prompts.user_id, prompts.name", "uq_prompts_user_name"),
        (
            "UNIQUE constraint failed: autoposts.user_id, autoposts.channel_id, autoposts.name",
            "uq_autoposts_user_channel_name",
        ),
        (
            "UNIQUE constraint failed: posts.autopost_id, posts.slot_date",
            "uq_posts_autopost_slot",
        ),
        ("CHECK constraint failed: ck_prompts_text_length", "ck_prompts_text_length"),
        ("FOREIGN KEY constraint failed", SQLITE_FOREIGN_KEY),
        ("UNIQUE constraint failed: unknown.column", None),
        ("NOT NULL constraint failed: posts.text", None),
    ],
)
def test_sqlite_names(message: str, expected: str | None) -> None:
    assert extract_constraint_name(sqlite(message), "sqlite") == expected


@pytest.mark.parametrize(
    ("constraint", "context", "expected_type"),
    [
        ("uq_channels_user_tg", {}, ChannelAlreadyExistsError),
        ("uq_channels_user_name", {"name": "Новости"}, ChannelNameTakenError),
        ("uq_prompts_user_name", {"name": "Анонс"}, PromptNameTakenError),
        ("uq_autoposts_user_channel_name", {"name": "Утро"}, AutoPostNameTakenError),
        ("uq_posts_autopost_slot", {}, InternalError),
        ("ck_autoposts_day_mask_range", {}, ScheduleDayMaskError),
        ("ck_autoposts_end_minute_differs_from_start", {}, ScheduleWindowError),
        ("ck_autoposts_start_minute_range", {"raw": "25:00"}, ScheduleTimeFormatError),
        ("ck_autoposts_end_minute_range", {"raw": "25:00"}, ScheduleTimeFormatError),
        ("ck_posts_content_matches_type", {"content_type": "text"}, PostTextEmptyError),
        ("ck_posts_content_matches_type", {"content_type": "photo"}, PostMediaInvalidError),
        ("ck_posts_content_matches_type", {"content_type": "video"}, PostMediaInvalidError),
        ("ck_prompts_text_length", {"text_length": 4100}, PromptTooLongError),
    ],
)
def test_constraint_is_mapped_to_its_error(
    constraint: str, context: dict[str, Any], expected_type: type[BotError]
) -> None:
    kind = "check" if constraint.startswith("ck_") else "unique"

    error = map_integrity_error(postgres(constraint, kind), pg_ctx(**context))

    assert type(error) is expected_type


def test_names_and_numbers_reach_the_error_text() -> None:
    taken = map_integrity_error(postgres("uq_channels_user_name"), pg_ctx(name="Новости"))
    too_long = map_integrity_error(
        postgres("ck_prompts_text_length", "check"), pg_ctx(text_length=4100)
    )

    assert "«Новости»" in taken.user_text()
    assert "4100" in too_long.user_text()
    assert "4000" in too_long.user_text()


def test_missing_context_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match=r"ErrorContext.name"):
        map_integrity_error(postgres("uq_prompts_user_name"), pg_ctx())
    with pytest.raises(ValueError, match=r"ErrorContext.text_length"):
        map_integrity_error(postgres("ck_prompts_text_length", "check"), pg_ctx())
    with pytest.raises(ValueError, match=r"ErrorContext.content_type"):
        map_integrity_error(postgres("ck_posts_content_matches_type", "check"), pg_ctx())


def test_the_original_error_is_kept_as_the_cause() -> None:
    original = postgres("uq_channels_user_tg")

    assert map_integrity_error(original, pg_ctx()).__cause__ is original


@pytest.mark.parametrize(
    "original",
    [
        postgres("ck_channels_problem_consistency", "check"),
        postgres("some_unknown_constraint"),
        integrity_error(Exception("boom")),
        sqlite("NOT NULL constraint failed: posts.text"),
        sqlite("UNIQUE constraint failed: unknown.column"),
    ],
)
def test_unknown_constraints_are_defects(original: IntegrityError) -> None:
    dialect = "sqlite" if "constraint failed" in str(original.orig) else "postgresql"

    error = map_integrity_error(original, ErrorContext(dialect=dialect))

    assert type(error) is UnmappedConstraintError
    assert error.__cause__ is original


# ------------------------------------------------------------------ foreign keys


@pytest.mark.parametrize(
    ("constraint", "expected_type"),
    [
        ("fk_channels_user_id_users", UserNotFoundError),
        ("fk_prompts_user_id_users", UserNotFoundError),
        ("fk_autoposts_channel_id_channels", ChannelNotFoundError),
        ("fk_autoposts_prompt_id_prompts", PromptNotFoundError),
        ("fk_posts_autopost_id_autoposts", AutoPostNotFoundError),
        ("fk_notes_post_id_posts", PostNotFoundError),
    ],
)
def test_foreign_key_on_write_points_to_the_missing_parent(
    constraint: str, expected_type: type[BotError]
) -> None:
    error = map_integrity_error(postgres(constraint, "foreign key"), pg_ctx(operation="update"))

    assert type(error) is expected_type


def test_foreign_key_on_delete_is_a_defect() -> None:
    error = map_integrity_error(
        postgres("fk_autoposts_channel_id_channels", "foreign key"), pg_ctx(operation="delete")
    )

    assert type(error) is InternalError


def test_foreign_key_of_sqlite_needs_the_parent_from_the_repository() -> None:
    original = sqlite("FOREIGN KEY constraint failed")

    assert type(map_integrity_error(original, sqlite_ctx(parent="channel"))) is (
        ChannelNotFoundError
    )
    assert type(map_integrity_error(original, sqlite_ctx())) is UnmappedConstraintError


def test_the_hint_of_the_repository_wins_over_the_name() -> None:
    error = map_integrity_error(
        postgres("fk_x_y_users", "foreign key"), pg_ctx(parent="channel", entity_id=5)
    )

    assert type(error) is ChannelNotFoundError
    assert error.channel_id == 5  # type: ignore[attr-defined]


def test_foreign_key_with_an_unreadable_name_is_a_defect() -> None:
    error = map_integrity_error(postgres("fk_composite_owner", "foreign key"), pg_ctx())

    assert type(error) is UnmappedConstraintError


# ------------------------------------------------------------------ other database errors


def test_other_database_errors_become_database_errors() -> None:
    original = OperationalError("SELECT secret_post_text FROM posts", {}, Exception("down"))

    error = translate_db_error(original, pg_ctx())

    assert type(error) is DatabaseError
    assert error.__cause__ is original
    assert "secret_post_text" not in error.log_msg


def test_integrity_errors_go_through_the_mapping() -> None:
    error = translate_db_error(postgres("uq_channels_user_tg"), pg_ctx())

    assert type(error) is ChannelAlreadyExistsError


# ------------------------------------------------------------------ the real SQLite


SQLITE_SCHEMA = [
    "PRAGMA foreign_keys=ON",
    "CREATE TABLE users (id INTEGER PRIMARY KEY)",
    """CREATE TABLE channels (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users (id),
        tg_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        CONSTRAINT uq_channels_user_tg UNIQUE (user_id, tg_id),
        CONSTRAINT uq_channels_user_name UNIQUE (user_id, name)
    )""",
    """CREATE TABLE prompts (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        text TEXT NOT NULL,
        CONSTRAINT uq_prompts_user_name UNIQUE (user_id, name),
        CONSTRAINT ck_prompts_text_length CHECK (length(text) <= 4000)
    )""",
    "INSERT INTO users (id) VALUES (1)",
    "INSERT INTO channels (user_id, tg_id, name) VALUES (1, 100, 'Новости')",
    "INSERT INTO prompts (user_id, name, text) VALUES (1, 'Анонс', 'Текст')",
]


async def violate(engine: AsyncEngine, statement: str) -> IntegrityError:
    """Run ``statement`` on the prepared schema and return the real ``IntegrityError``."""
    async with engine.begin() as connection:
        for sql in SQLITE_SCHEMA:
            await connection.execute(text(sql))
    async with create_session_factory(engine)() as session:
        with pytest.raises(IntegrityError) as caught:
            await session.execute(text(statement))
    return caught.value


async def test_real_sqlite_unique_violation_of_the_telegram_id(bare_engine: AsyncEngine) -> None:
    error = await violate(
        bare_engine, "INSERT INTO channels (user_id, tg_id, name) VALUES (1, 100, 'Другое')"
    )

    mapped = map_integrity_error(error, sqlite_ctx(name="Другое"))

    assert type(mapped) is ChannelAlreadyExistsError


async def test_real_sqlite_unique_violation_of_the_name(bare_engine: AsyncEngine) -> None:
    error = await violate(
        bare_engine, "INSERT INTO channels (user_id, tg_id, name) VALUES (1, 200, 'Новости')"
    )

    mapped = map_integrity_error(error, sqlite_ctx(name="Новости"))

    assert type(mapped) is ChannelNameTakenError
    assert "«Новости»" in mapped.user_text()


async def test_real_sqlite_prompt_name_violation(bare_engine: AsyncEngine) -> None:
    error = await violate(
        bare_engine, "INSERT INTO prompts (user_id, name, text) VALUES (1, 'Анонс', 'x')"
    )

    assert type(map_integrity_error(error, sqlite_ctx(name="Анонс"))) is PromptNameTakenError


async def test_real_sqlite_check_violation(bare_engine: AsyncEngine) -> None:
    long_text = "x" * 4001
    error = await violate(
        bare_engine,
        f"INSERT INTO prompts (user_id, name, text) VALUES (1, 'Другой', '{long_text}')",
    )

    mapped = map_integrity_error(error, sqlite_ctx(text_length=4001))

    assert type(mapped) is PromptTooLongError
    assert mapped.n == 4001  # type: ignore[attr-defined]


async def test_real_sqlite_foreign_key_violation(bare_engine: AsyncEngine) -> None:
    error = await violate(
        bare_engine, "INSERT INTO channels (user_id, tg_id, name) VALUES (99, 300, 'Чужой')"
    )

    mapped = map_integrity_error(error, sqlite_ctx(parent="user", entity_id=99))

    assert type(mapped) is UserNotFoundError
