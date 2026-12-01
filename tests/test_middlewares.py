"""Tests for middlewares, called directly without a running dispatcher."""

from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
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
from bot.states.session import STREAK_KEY
from bot.ui.renderer import Renderer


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


async def test_services_middleware_provides_a_renderer_for_a_message(
    fsm_state: FSMContext,
) -> None:
    update = message_update(user_id=1)
    data: dict[str, Any] = {"bot": AsyncMock(), "state": fsm_state}
    handler = AsyncMock(return_value="handled")

    result = await ServicesMiddleware()(handler, update, data)

    assert result == "handled"
    assert isinstance(data["ui"], Renderer)
    assert data["ui"]._event is update.message
    handler.assert_awaited_once_with(update, data)


async def test_services_middleware_provides_a_renderer_for_a_button_press(
    fsm_state: FSMContext,
) -> None:
    bot = AsyncMock()
    update = callback_update(user_id=1, bot=bot)
    data: dict[str, Any] = {"bot": bot, "state": fsm_state}

    await ServicesMiddleware()(AsyncMock(), update, data)

    assert data["ui"]._event is update.callback_query


async def test_services_middleware_gives_no_renderer_to_service_updates(
    fsm_state: FSMContext,
) -> None:
    data: dict[str, Any] = {"bot": AsyncMock(), "state": fsm_state}

    await ServicesMiddleware()(AsyncMock(), my_chat_member_update(user_id=1), data)

    assert "ui" not in data


@pytest.mark.parametrize("missing", ["bot", "state"])
async def test_services_middleware_needs_the_bot_and_the_state(
    fsm_state: FSMContext, missing: str
) -> None:
    data: dict[str, Any] = {"bot": AsyncMock(), "state": fsm_state}
    del data[missing]
    handler = AsyncMock(return_value="handled")

    result = await ServicesMiddleware()(handler, message_update(user_id=1), data)

    assert result == "handled"
    assert "ui" not in data


async def test_services_middleware_passes_other_events_through() -> None:
    data: dict[str, Any] = {}
    handler = AsyncMock(return_value="handled")

    assert await ServicesMiddleware()(handler, make_user(1), data) == "handled"
    assert data == {}


async def failing_handler(event: object, data: dict[str, Any]) -> None:
    raise RuntimeError("boom")


async def streak_of(state: FSMContext) -> Any:
    return (await state.get_data()).get(STREAK_KEY)


async def test_streak_counts_the_same_error_in_a_row(fsm_state: FSMContext) -> None:
    middleware = StreakMiddleware()
    data: dict[str, Any] = {"state": fsm_state}

    for expected in (1, 2, 3):
        with pytest.raises(RuntimeError, match="boom"):
            await middleware(failing_handler, make_user(1), data)
        assert await streak_of(fsm_state) == {"error": "RuntimeError", "count": expected}


async def test_streak_restarts_when_the_error_class_changes(fsm_state: FSMContext) -> None:
    middleware = StreakMiddleware()
    data: dict[str, Any] = {"state": fsm_state}

    async def other_failure(event: object, data: dict[str, Any]) -> None:
        raise ValueError("other")

    for _ in range(2):
        with pytest.raises(RuntimeError):
            await middleware(failing_handler, make_user(1), data)
    with pytest.raises(ValueError, match="other"):
        await middleware(other_failure, make_user(1), data)

    assert await streak_of(fsm_state) == {"error": "ValueError", "count": 1}


async def test_streak_is_removed_by_a_successful_handler(fsm_state: FSMContext) -> None:
    middleware = StreakMiddleware()
    data: dict[str, Any] = {"state": fsm_state}
    await fsm_state.update_data({"form": {"name": "draft"}})
    with pytest.raises(RuntimeError):
        await middleware(failing_handler, make_user(1), data)

    result = await middleware(AsyncMock(return_value="handled"), make_user(1), data)

    assert result == "handled"
    assert await streak_of(fsm_state) is None
    assert (await fsm_state.get_data())["form"] == {"name": "draft"}, "other keys are untouched"


async def test_streak_leaves_the_data_alone_when_nothing_failed(fsm_state: FSMContext) -> None:
    await StreakMiddleware()(AsyncMock(), make_user(1), {"state": fsm_state})

    assert await fsm_state.get_data() == {}


async def test_streak_works_without_a_state() -> None:
    middleware = StreakMiddleware()

    assert await middleware(AsyncMock(return_value="handled"), make_user(1), {}) == "handled"
    with pytest.raises(RuntimeError, match="boom"):
        await middleware(failing_handler, make_user(1), {})


async def test_streak_bookkeeping_never_hides_the_error() -> None:
    state = MagicMock()
    state.get_data = AsyncMock(side_effect=ConnectionError("storage is down"))

    with pytest.raises(RuntimeError, match="boom"):
        await StreakMiddleware()(failing_handler, make_user(1), {"state": state})


async def test_streak_bookkeeping_never_fails_a_successful_handler() -> None:
    state = MagicMock()
    state.get_data = AsyncMock(side_effect=ConnectionError("storage is down"))

    result = await StreakMiddleware()(
        AsyncMock(return_value="handled"), make_user(1), {"state": state}
    )

    assert result == "handled"


async def test_user_middleware_passes_everything_through_for_now() -> None:
    handler = AsyncMock(return_value="handled")
    update = types.Update(update_id=1)
    data: dict[str, Any] = {"key": "value"}

    result = await UserMiddleware()(handler, update, data)

    assert result == "handled"
    assert data == {"key": "value"}
    handler.assert_awaited_once_with(update, data)
