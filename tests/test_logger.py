"""Tests for the structured logger."""

import asyncio
import io
import json
import logging
import re
from collections.abc import Iterator
from typing import Any

import pytest

from bot import logger as bot_logger

TOKEN = "123456789:AAEhBOweik6ad9r_QXMENQjcrTu-oiT3Jma"


@pytest.fixture
def capture() -> Iterator[tuple[logging.Logger, io.StringIO, list[logging.Handler]]]:
    """A private logger with a text handler, and a way to swap the formatter."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(bot_logger.TextFormatter())
    logger = logging.getLogger("test.logger")
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield logger, stream, [handler]
    logger.handlers = []


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers = handlers
    root.setLevel(level)


def json_lines(stream: io.StringIO) -> list[dict[str, Any]]:
    return [json.loads(line) for line in stream.getvalue().splitlines()]


def test_text_record_has_time_level_logger_and_message(capture: Any) -> None:
    logger, stream, _ = capture

    logger.info("hello %s", "world")

    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z INFO     test\.logger: hello world\n",
        stream.getvalue(),
    )


def test_context_fields_follow_the_message(capture: Any) -> None:
    logger, stream, _ = capture

    with bot_logger.log_context(user_id=7, update_id=42):
        logger.info("inside")
    logger.info("outside")

    inside, outside = stream.getvalue().splitlines()
    assert inside.endswith("test.logger: inside [user_id=7 update_id=42]")
    assert outside.endswith("test.logger: outside")


def test_nested_contexts_add_up_and_unwind(capture: Any) -> None:
    logger, stream, _ = capture

    with bot_logger.log_context(user_id=1):
        with bot_logger.log_context(job="generation", post_id=9):
            logger.info("deep")
        logger.info("shallow")

    deep, shallow = stream.getvalue().splitlines()
    assert deep.endswith("[user_id=1 job=generation post_id=9]")
    assert shallow.endswith("[user_id=1]")
    assert bot_logger.get_log_context() == {}


def test_context_is_removed_when_the_block_fails() -> None:
    with pytest.raises(RuntimeError), bot_logger.log_context(user_id=1):
        raise RuntimeError("boom")

    assert bot_logger.get_log_context() == {}


def test_none_values_are_ignored() -> None:
    with bot_logger.log_context(user_id=1, post_id=None):
        assert bot_logger.get_log_context() == {"user_id": 1}


def test_unknown_context_fields_are_rejected() -> None:
    with pytest.raises(ValueError, match="password"), bot_logger.log_context(password="x"):
        pass


async def test_contexts_of_concurrent_tasks_do_not_mix() -> None:
    async def worker(user_id: int) -> int | None:
        with bot_logger.log_context(user_id=user_id):
            await asyncio.sleep(0.01 * (3 - user_id))
            seen = bot_logger.get_log_context().get("user_id")
            return seen if isinstance(seen, int) else None

    results = await asyncio.gather(*(worker(n) for n in (1, 2, 3)))

    assert results == [1, 2, 3]


def test_json_record_has_the_context_as_fields(capture: Any) -> None:
    logger, stream, handlers = capture
    handlers[0].setFormatter(bot_logger.JsonFormatter())

    with bot_logger.log_context(user_id=5, update_id=6):
        logger.warning("Привет")

    (record,) = json_lines(stream)
    assert record["level"] == "WARNING"
    assert record["logger"] == "test.logger"
    assert record["message"] == "Привет"
    assert record["user_id"] == 5
    assert record["update_id"] == 6
    assert record["ts"].endswith("Z")


def test_json_record_contains_the_traceback_with_the_cause(capture: Any) -> None:
    logger, stream, handlers = capture
    handlers[0].setFormatter(bot_logger.JsonFormatter())

    try:
        try:
            raise ValueError("root cause")
        except ValueError as cause:
            raise RuntimeError("wrapper") from cause
    except RuntimeError:
        logger.error("failed", exc_info=True)

    (record,) = json_lines(stream)
    assert "RuntimeError: wrapper" in record["exception"]
    assert "ValueError: root cause" in record["exception"]


def test_text_record_contains_the_traceback(capture: Any) -> None:
    logger, stream, _ = capture

    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logger.error("failed", exc_info=True)

    assert "Traceback (most recent call last)" in stream.getvalue()
    assert "RuntimeError: boom" in stream.getvalue()


def test_bot_token_is_masked_in_messages(capture: Any) -> None:
    logger, stream, _ = capture

    logger.info("GET https://api.telegram.org/bot%s/getMe failed", TOKEN)

    assert TOKEN not in stream.getvalue()
    assert "AAEhBOweik" not in stream.getvalue()
    assert "https://api.telegram.org/bot<redacted>/getMe failed" in stream.getvalue()


def test_bot_token_is_masked_in_json_and_in_tracebacks(capture: Any) -> None:
    logger, stream, handlers = capture
    handlers[0].setFormatter(bot_logger.JsonFormatter())

    try:
        raise RuntimeError(f"request to bot{TOKEN} failed")
    except RuntimeError:
        logger.error("failed", exc_info=True)

    assert TOKEN not in stream.getvalue()
    assert "<redacted>" in stream.getvalue()


def test_ordinary_text_with_a_colon_is_not_masked() -> None:
    text = "Time 12:30:45, ratio 3:2, order 1234567:ok"

    assert bot_logger.redact(text) == text


@pytest.mark.usefixtures("restore_root_logger")
def test_setup_installs_one_handler_even_when_called_twice() -> None:
    bot_logger.setup("DEBUG")
    bot_logger.setup("INFO", json_logs=True)

    ours = [h for h in logging.getLogger().handlers if h.get_name() == "postedai-console"]
    assert len(ours) == 1
    assert isinstance(ours[0].formatter, bot_logger.JsonFormatter)
    assert logging.getLogger().level == logging.INFO


@pytest.mark.usefixtures("restore_root_logger")
def test_setup_accepts_lower_case_levels_and_rejects_unknown_ones() -> None:
    bot_logger.setup("warning")
    assert logging.getLogger().level == logging.WARNING

    with pytest.raises(ValueError, match="LOUD"):
        bot_logger.setup("loud")


@pytest.mark.usefixtures("restore_root_logger")
def test_setup_silences_sql_statement_logging() -> None:
    bot_logger.setup("DEBUG")

    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING
