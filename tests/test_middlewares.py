"""Tests for middlewares, called directly without a running dispatcher."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from aiogram.exceptions import TelegramAPIError
from aiogram.methods import AnswerCallbackQuery
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from bot.config import Limits
from bot.db.engine import create_session_factory
from bot.middlewares import (
    DbMiddleware,
    ServicesMiddleware,
    StreakMiddleware,
    ThrottlingMiddleware,
    UserMiddleware,
)


class Ticker:
    """A controllable replacement for ``time.monotonic``."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make_user(user_id: int) -> types.User:
    return types.User(id=user_id, is_bot=False, first_name="Anna")


def message_update(user_id: int, update_id: int = 1) -> types.Update:
    message = types.Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=types.Chat(id=user_id, type="private"),
        from_user=make_user(user_id),
        text="hello",
    )
    return types.Update(update_id=update_id, message=message)


def callback_update(user_id: int, bot: AsyncMock, update_id: int = 2) -> types.Update:
    query = types.CallbackQuery(
        id="query-1",
        from_user=make_user(user_id),
        chat_instance="instance",
        data="payload",
    ).as_(bot)
    return types.Update(update_id=update_id, callback_query=query)


def my_chat_member_update(user_id: int) -> types.Update:
    user = make_user(user_id)
    event = types.ChatMemberUpdated(
        chat=types.Chat(id=user_id, type="private"),
        from_user=user,
        date=datetime.now(UTC),
        old_chat_member=types.ChatMemberMember(user=user),
        new_chat_member=types.ChatMemberLeft(user=user),
    )
    return types.Update(update_id=3, my_chat_member=event)


async def test_throttling_drops_the_second_update_inside_the_interval() -> None:
    middleware = ThrottlingMiddleware(interval=1.0, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = message_update(user_id=1)

    assert await middleware(handler, update, {}) == "handled"
    assert await middleware(handler, update, {}) is None
    assert handler.await_count == 1


async def test_throttling_lets_updates_through_after_the_interval() -> None:
    ticker = Ticker()
    middleware = ThrottlingMiddleware(interval=1.0, monotonic=ticker)
    handler = AsyncMock(return_value="handled")
    update = message_update(user_id=1)

    await middleware(handler, update, {})
    ticker.now += 0.75
    await middleware(handler, update, {})
    ticker.now += 0.25
    await middleware(handler, update, {})

    assert handler.await_count == 2


async def test_throttling_is_tracked_per_user() -> None:
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")

    await middleware(handler, message_update(user_id=1), {})
    await middleware(handler, message_update(user_id=2), {})

    assert handler.await_count == 2


async def test_throttling_counts_messages_and_callbacks_together() -> None:
    bot = AsyncMock()
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")

    await middleware(handler, message_update(user_id=1), {})
    result = await middleware(handler, callback_update(user_id=1, bot=bot), {})

    assert result is None
    assert handler.await_count == 1


async def test_throttled_callback_query_is_answered_without_text() -> None:
    bot = AsyncMock()
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = callback_update(user_id=1, bot=bot)

    await middleware(handler, update, {})
    bot.assert_not_awaited()
    await middleware(handler, update, {})

    bot.assert_awaited_once()
    method = bot.await_args.args[0]  # pyright: ignore[reportOptionalMemberAccess]
    assert isinstance(method, AnswerCallbackQuery)
    assert method.callback_query_id == "query-1"
    assert method.text is None
    assert handler.await_count == 1


async def test_throttling_survives_a_failing_callback_answer() -> None:
    failing_method = AnswerCallbackQuery(callback_query_id="query-1")
    bot = AsyncMock(side_effect=TelegramAPIError(method=failing_method, message="too old"))
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = callback_update(user_id=1, bot=bot)

    await middleware(handler, update, {})
    result = await middleware(handler, update, {})

    assert result is None


async def test_my_chat_member_updates_are_never_throttled() -> None:
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = my_chat_member_update(user_id=1)

    await middleware(handler, update, {})
    await middleware(handler, update, {})

    assert handler.await_count == 2


async def test_my_chat_member_does_not_use_up_the_users_interval() -> None:
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")

    await middleware(handler, my_chat_member_update(user_id=1), {})
    await middleware(handler, message_update(user_id=1), {})

    assert handler.await_count == 2


async def test_throttling_ignores_updates_without_a_sender() -> None:
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = types.Update(update_id=1)

    await middleware(handler, update, {})
    await middleware(handler, update, {})

    assert handler.await_count == 2


async def test_throttling_passes_events_that_are_not_updates() -> None:
    middleware = ThrottlingMiddleware(interval=60, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")

    await middleware(handler, make_user(1), {})
    await middleware(handler, make_user(1), {})

    assert handler.await_count == 2


async def test_zero_interval_disables_throttling() -> None:
    middleware = ThrottlingMiddleware(interval=0, monotonic=Ticker())
    handler = AsyncMock(return_value="handled")
    update = message_update(user_id=1)

    await middleware(handler, update, {})
    await middleware(handler, update, {})

    assert handler.await_count == 2


def test_negative_interval_is_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        ThrottlingMiddleware(interval=-1)


async def test_stale_users_are_forgotten_when_too_many_are_tracked() -> None:
    ticker = Ticker()
    middleware = ThrottlingMiddleware(interval=1.0, max_tracked_users=1, monotonic=ticker)
    handler = AsyncMock(return_value="handled")

    await middleware(handler, message_update(user_id=1), {})
    ticker.now += 10
    await middleware(handler, message_update(user_id=2), {})

    assert set(middleware._last_accepted) == {2}


def test_default_interval_comes_from_limits() -> None:
    assert ThrottlingMiddleware()._interval == Limits.THROTTLE_INTERVAL


async def create_scratch_table(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(text("CREATE TABLE scratch (id INTEGER)"))


async def scratch_rows(engine: AsyncEngine) -> int:
    async with create_session_factory(engine)() as session:
        return int(await session.scalar(text("SELECT count(*) FROM scratch")) or 0)


async def test_db_middleware_provides_a_session_and_releases_it(bare_engine: AsyncEngine) -> None:
    seen: list[AsyncSession] = []

    async def handler(event: object, data: dict[str, Any]) -> str:
        seen.append(data["session"])
        await data["session"].execute(text("SELECT 1"))
        return "handled"

    middleware = DbMiddleware(create_session_factory(bare_engine))
    result = await middleware(handler, types.Update(update_id=1), {})

    assert result == "handled"
    assert isinstance(seen[0], AsyncSession)
    assert not seen[0].in_transaction()


async def test_db_middleware_does_not_commit(bare_engine: AsyncEngine) -> None:
    await create_scratch_table(bare_engine)

    async def handler(event: object, data: dict[str, Any]) -> str:
        await data["session"].execute(text("INSERT INTO scratch VALUES (1)"))
        return "handled"

    middleware = DbMiddleware(create_session_factory(bare_engine))
    await middleware(handler, types.Update(update_id=1), {})

    assert await scratch_rows(bare_engine) == 0


async def test_data_committed_by_the_handler_is_kept(bare_engine: AsyncEngine) -> None:
    await create_scratch_table(bare_engine)

    async def handler(event: object, data: dict[str, Any]) -> None:
        await data["session"].execute(text("INSERT INTO scratch VALUES (1)"))
        await data["session"].commit()

    middleware = DbMiddleware(create_session_factory(bare_engine))
    await middleware(handler, types.Update(update_id=1), {})

    assert await scratch_rows(bare_engine) == 1


async def test_db_middleware_rolls_back_and_reraises_when_the_handler_fails(
    bare_engine: AsyncEngine,
) -> None:
    await create_scratch_table(bare_engine)

    async def handler(event: object, data: dict[str, Any]) -> None:
        await data["session"].execute(text("INSERT INTO scratch VALUES (1)"))
        raise RuntimeError("boom")

    middleware = DbMiddleware(create_session_factory(bare_engine))
    with pytest.raises(RuntimeError, match="boom"):
        await middleware(handler, types.Update(update_id=1), {})

    assert await scratch_rows(bare_engine) == 0


async def test_failing_rollback_does_not_hide_the_handler_error() -> None:
    session = MagicMock()
    session.in_transaction.return_value = True
    session.rollback = AsyncMock(side_effect=ConnectionError("connection lost"))
    session.close = AsyncMock()

    async def handler(event: object, data: dict[str, Any]) -> None:
        raise RuntimeError("handler failed")

    middleware = DbMiddleware(lambda: session)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="handler failed"):
        await middleware(handler, types.Update(update_id=1), {})

    session.close.assert_awaited_once()


async def test_session_is_closed_even_without_an_open_transaction() -> None:
    session = MagicMock()
    session.in_transaction.return_value = False
    session.rollback = AsyncMock()
    session.close = AsyncMock()

    middleware = DbMiddleware(lambda: session)  # type: ignore[arg-type]
    await middleware(AsyncMock(return_value="handled"), types.Update(update_id=1), {})

    session.rollback.assert_not_awaited()
    session.close.assert_awaited_once()


@pytest.mark.parametrize("middleware_class", [ServicesMiddleware, UserMiddleware, StreakMiddleware])
async def test_placeholder_middlewares_pass_everything_through(
    middleware_class: type[ServicesMiddleware | UserMiddleware | StreakMiddleware],
) -> None:
    handler = AsyncMock(return_value="handled")
    update = types.Update(update_id=1)
    data: dict[str, Any] = {"key": "value"}

    result = await middleware_class()(handler, update, data)

    assert result == "handled"
    assert data == {"key": "value"}
    handler.assert_awaited_once_with(update, data)
