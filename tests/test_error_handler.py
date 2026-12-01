"""Tests for the global error handler, with a mocked renderer and a real FSM context."""

import io
import logging
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.methods import AnswerCallbackQuery

from bot import logger as bot_logger
from bot.exceptions.ai import AIBusyError, AITimeoutError
from bot.exceptions.base import BotError, ErrorAction, ErrorUI, InternalError
from bot.exceptions.channel import BotNotAdminError, ChannelNameTakenError, ChannelNotFoundError
from bot.exceptions.schedule import ScheduleDayMaskError
from bot.exceptions.telegram import TelegramRateLimitError, TelegramUserBlockedError
from bot.handlers import errors as errors_module
from bot.handlers.errors import on_error
from bot.keyboards.inline import cancel_keyboard
from bot.keyboards.texts import ERROR_STREAK_HINT
from bot.states.session import FORM_KEY, NAV_KEY, SCREEN_KEY, STREAK_KEY
from bot.ui.navigation import ERROR_SCREEN_ID, ScreenRegistry
from bot.ui.renderer import ScreenRef
from bot.ui.screens import NavMode, RenderMode, Screen, ScreenContext

USER_ID = 7
UPDATE_ID = 11


def make_message(user_id: int = USER_ID) -> SimpleNamespace:
    return SimpleNamespace(from_user=SimpleNamespace(id=user_id), answer=AsyncMock())


def make_callback(data: str | None = "pr:try:5:0:1:0", user_id: int = USER_ID) -> SimpleNamespace:
    message = MagicMock(spec=types.Message)
    message.answer = AsyncMock()
    return SimpleNamespace(
        from_user=SimpleNamespace(id=user_id), data=data, answer=AsyncMock(), message=message
    )


def make_update(
    *, message: Any = None, callback: Any = None, my_chat_member: Any = None
) -> SimpleNamespace:
    return SimpleNamespace(
        update_id=UPDATE_ID,
        message=message,
        callback_query=callback,
        my_chat_member=my_chat_member,
    )


async def handle(
    exception: BaseException,
    update: SimpleNamespace,
    state: FSMContext | None,
    ui: AsyncMock | None,
) -> bool:
    event = SimpleNamespace(update=update, exception=exception)
    return await on_error(event, bot=AsyncMock(), ui=ui, state=state)  # type: ignore[arg-type]


def keyboard_callbacks(screen: Screen) -> list[str]:
    assert isinstance(screen.markup, types.InlineKeyboardMarkup)
    return [button.callback_data or "" for row in screen.markup.inline_keyboard for button in row]


def shown(ui: AsyncMock) -> Screen:
    ui.show.assert_awaited_once()
    return ui.show.await_args.args[0]


@pytest.fixture
def ui() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def screens(monkeypatch: pytest.MonkeyPatch) -> ScreenRegistry:
    """An empty registry in place of the global one."""
    registry = ScreenRegistry()
    monkeypatch.setattr(errors_module, "registry", registry)
    return registry


async def start_step(state: FSMContext, screen_id: str = "S-STEP", **args: int | str) -> None:
    """Pretend the user is in a form step that is shown by the screen ``screen_id``."""
    reference = ScreenRef(chat_id=100, message_id=5, kind="text", id=screen_id, args=dict(args))
    await state.set_state("Form:name")
    await state.update_data({SCREEN_KEY: reference.to_raw(), FORM_KEY: {"name": "draft"}})


async def test_an_error_screen_is_shown_for_a_button_press(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    callback = make_callback()
    error = ChannelNotFoundError(1)

    handled = await handle(error, make_update(callback=callback), fsm_state, ui)

    assert handled is True
    screen = shown(ui)
    assert screen.id == ERROR_SCREEN_ID
    assert screen.text == error.user_text()
    assert screen.error is True
    assert (screen.render, screen.nav) == (RenderMode.REPLACE, NavMode.PUSH)
    assert keyboard_callbacks(screen) == ["ch:list:0:0:1:0", "nv:back", "nv:home"]
    callback.answer.assert_awaited_once_with(None, show_alert=False)


async def test_an_error_screen_is_shown_for_a_message(fsm_state: FSMContext, ui: AsyncMock) -> None:
    message = make_message()

    await handle(ChannelNotFoundError(1), make_update(message=message), fsm_state, ui)

    assert shown(ui).id == ERROR_SCREEN_ID
    message.answer.assert_not_awaited()


async def test_the_form_is_dropped_when_the_error_does_not_keep_it(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    await start_step(fsm_state)
    await fsm_state.update_data({NAV_KEY: [{"id": "S-BACK", "args": {}}]})

    await handle(ChannelNotFoundError(1), make_update(callback=make_callback()), fsm_state, ui)

    data = await fsm_state.get_data()
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in data
    assert SCREEN_KEY in data, "the session keys survive"
    assert data[NAV_KEY] == [{"id": "S-BACK", "args": {}}]


async def test_the_form_is_kept_when_the_error_keeps_it(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    await start_step(fsm_state)

    await handle(AITimeoutError("90 s"), make_update(callback=make_callback()), fsm_state, ui)

    assert await fsm_state.get_state() == "Form:name"
    assert (await fsm_state.get_data())[FORM_KEY] == {"name": "draft"}


async def test_reask_shows_the_same_step_with_the_error_above_it(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    seen: list[dict[str, Any]] = []

    @screens.register("S-STEP")
    async def build_step(ctx: ScreenContext, id: int) -> Screen:
        seen.append({"id": id, "user": ctx.user_id})
        return Screen(
            id="S-STEP",
            text="Введите название:",
            args={"id": id},
            markup=cancel_keyboard(),
            render=RenderMode.EDIT,
            nav=NavMode.PUSH,
        )

    await start_step(fsm_state, id=3)
    error = ChannelNameTakenError("Новости")

    await handle(error, make_update(message=make_message()), fsm_state, ui)

    screen = shown(ui)
    assert seen == [{"id": 3, "user": USER_ID}]
    assert screen.id == "S-STEP"
    assert screen.text == f"{error.user_text()}\n\nВведите название:"
    assert (screen.render, screen.nav, screen.error) == (RenderMode.REPLACE, NavMode.REPLACE, False)
    assert keyboard_callbacks(screen) == ["nv:cancel"]
    assert await fsm_state.get_state() == "Form:name", "the form is kept"
    assert (await fsm_state.get_data())[FORM_KEY] == {"name": "draft"}


async def test_reask_without_a_known_step_falls_back_to_an_error_screen(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await fsm_state.set_state("Form:name")
    await fsm_state.update_data({FORM_KEY: {"name": "draft"}})

    await handle(ChannelNameTakenError("x"), make_update(message=make_message()), fsm_state, ui)

    assert shown(ui).id == ERROR_SCREEN_ID
    assert await fsm_state.get_state() == "Form:name", "the form is still kept"


async def test_reask_with_an_unregistered_step_falls_back_to_an_error_screen(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_step(fsm_state, screen_id="S-REMOVED")

    await handle(ChannelNameTakenError("x"), make_update(message=make_message()), fsm_state, ui)

    assert shown(ui).id == ERROR_SCREEN_ID


async def test_reask_survives_a_failing_step_builder(
    fsm_state: FSMContext,
    ui: AsyncMock,
    screens: ScreenRegistry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    @screens.register("S-STEP")
    async def broken(ctx: ScreenContext) -> Screen:
        raise RuntimeError("builder failed")

    await start_step(fsm_state)

    with caplog.at_level(logging.WARNING, logger="bot.handlers.errors"):
        await handle(ChannelNameTakenError("x"), make_update(message=make_message()), fsm_state, ui)

    assert shown(ui).id == ERROR_SCREEN_ID
    assert "Could not rebuild screen S-STEP" in caplog.text


async def test_reask_drops_the_step_text_when_everything_would_not_fit(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    @screens.register("S-STEP")
    async def build_step(ctx: ScreenContext) -> Screen:
        return Screen(id="S-STEP", text="x" * 4090, markup=cancel_keyboard())

    await start_step(fsm_state)
    error = ChannelNameTakenError("Новости")

    await handle(error, make_update(message=make_message()), fsm_state, ui)

    screen = shown(ui)
    assert screen.text == error.user_text()
    assert keyboard_callbacks(screen) == ["nv:cancel"], "the keyboard of the step stays"


async def test_an_alert_is_a_popup_over_the_button(fsm_state: FSMContext, ui: AsyncMock) -> None:
    callback = make_callback()
    error = ScheduleDayMaskError("0")

    await handle(error, make_update(callback=callback), fsm_state, ui)

    callback.answer.assert_awaited_once_with(error.user_text(escape=False), show_alert=True)
    ui.show.assert_not_awaited()


async def test_the_text_of_an_alert_is_plain_and_short(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    callback = make_callback()
    error = TelegramRateLimitError(30)
    error.user_message = "A & B <b> " + "x" * 300

    await handle(error, make_update(callback=callback), fsm_state, ui)

    text = callback.answer.await_args.args[0]
    assert text.startswith("A & B <b> ")
    assert len(text) == 200


async def test_user_input_in_an_alert_is_not_html_escaped(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    class NamedAlert(BotError):  # noqa [N818]
        user_message = "Файл {name} не найден."
        ui = ErrorUI.ALERT

        def __init__(self, name: str) -> None:
            super().__init__("missing")
            self.name = name

    callback = make_callback()

    await handle(NamedAlert("<b>A&B</b>"), make_update(callback=callback), fsm_state, ui)

    callback.answer.assert_awaited_once_with("Файл <b>A&B</b> не найден.", show_alert=True)


async def test_an_alert_for_a_message_becomes_an_error_screen(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    await handle(AIBusyError("running"), make_update(message=make_message()), fsm_state, ui)

    assert shown(ui).id == ERROR_SCREEN_ID


async def test_an_alert_keeps_the_form(fsm_state: FSMContext, ui: AsyncMock) -> None:
    await start_step(fsm_state)

    await handle(ScheduleDayMaskError(), make_update(callback=make_callback()), fsm_state, ui)

    assert await fsm_state.get_state() == "Form:name"


# -------------------------------------------------------------------------------- silent


async def test_a_silent_error_only_answers_the_callback(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    callback = make_callback()

    await handle(TelegramUserBlockedError("blocked"), make_update(callback=callback), fsm_state, ui)

    callback.answer.assert_awaited_once_with(None, show_alert=False)
    ui.show.assert_not_awaited()


async def test_a_silent_error_for_a_message_shows_nothing(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    message = make_message()

    await handle(TelegramUserBlockedError("blocked"), make_update(message=message), fsm_state, ui)

    ui.show.assert_not_awaited()
    message.answer.assert_not_awaited()


async def test_a_silent_error_leaves_the_form_alone(fsm_state: FSMContext, ui: AsyncMock) -> None:
    await start_step(fsm_state)

    await handle(
        TelegramUserBlockedError("blocked"), make_update(callback=make_callback()), fsm_state, ui
    )

    assert await fsm_state.get_state() == "Form:name"


# --------------------------------------------------------------------- unexpected errors


async def test_an_unexpected_exception_becomes_an_internal_error(
    fsm_state: FSMContext, ui: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    original = KeyError("secret detail")

    with caplog.at_level(logging.INFO, logger="bot.handlers.errors"):
        handled = await handle(original, make_update(message=make_message()), fsm_state, ui)

    assert handled is True
    screen = shown(ui)
    assert screen.text == InternalError("x").user_text()
    assert "secret detail" not in screen.text
    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert record.exc_info[1] is original, "the traceback is the one of the real failure"


async def test_an_internal_error_keeps_its_cause_for_the_log(
    fsm_state: FSMContext, ui: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    error = InternalError("db is down")
    error.__cause__ = ConnectionError("refused")

    with caplog.at_level(logging.INFO, logger="bot.handlers.errors"):
        await handle(error, make_update(message=make_message()), fsm_state, ui)

    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert record.exc_info[1] is error
    assert "db is down" in record.getMessage()


@pytest.mark.parametrize(
    ("error", "level"),
    [
        (ChannelNameTakenError("x"), logging.INFO),
        (ScheduleDayMaskError(), logging.INFO),
        (ChannelNotFoundError(1), logging.WARNING),
        (TelegramRateLimitError(5), logging.INFO),
        (InternalError("x"), logging.ERROR),
    ],
    ids=lambda value: type(value).__name__ if isinstance(value, BotError) else str(value),
)
async def test_the_log_level_follows_the_kind_of_error(
    fsm_state: FSMContext,
    ui: AsyncMock,
    caplog: pytest.LogCaptureFixture,
    error: BotError,
    level: int,
) -> None:
    with caplog.at_level(logging.DEBUG, logger="bot.handlers.errors"):
        await handle(error, make_update(callback=make_callback()), fsm_state, ui)

    (record,) = caplog.records
    assert record.levelno == level
    assert (record.exc_info is not None) == (level == logging.ERROR)


@pytest.fixture
def log_output() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(bot_logger.TextFormatter())
    logger = logging.getLogger("bot.handlers.errors")
    old_level, old_propagate = logger.level, logger.propagate
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    yield stream
    logger.removeHandler(handler)
    logger.setLevel(old_level)
    logger.propagate = old_propagate


async def test_the_log_record_carries_the_user_and_the_update(
    fsm_state: FSMContext, ui: AsyncMock, log_output: io.StringIO
) -> None:
    await handle(ChannelNotFoundError(1), make_update(message=make_message()), fsm_state, ui)

    assert f"[user_id={USER_ID} update_id={UPDATE_ID}]" in log_output.getvalue()
    assert bot_logger.get_log_context() == {}, "the context ends with the handler"


# ------------------------------------------------------------------------------- streaks


@pytest.mark.parametrize(("count", "hinted"), [(1, False), (2, False), (3, True), (7, True)])
async def test_the_hint_appears_when_the_same_error_repeats(
    fsm_state: FSMContext, ui: AsyncMock, count: int, hinted: bool
) -> None:
    await fsm_state.update_data({STREAK_KEY: {"error": "ChannelNotFoundError", "count": count}})

    await handle(ChannelNotFoundError(1), make_update(callback=make_callback()), fsm_state, ui)

    assert (ERROR_STREAK_HINT in shown(ui).text) is hinted


async def test_a_damaged_streak_is_ignored(fsm_state: FSMContext, ui: AsyncMock) -> None:
    await fsm_state.update_data({STREAK_KEY: "garbage"})

    await handle(ChannelNotFoundError(1), make_update(callback=make_callback()), fsm_state, ui)

    assert ERROR_STREAK_HINT not in shown(ui).text


# --------------------------------------------------------------------------------- retry


async def test_retry_repeats_the_button_that_was_pressed(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    callback = make_callback(data="pr:try:5:0:1:0")

    await handle(AITimeoutError("90 s"), make_update(callback=callback), fsm_state, ui)

    assert keyboard_callbacks(shown(ui)) == ["pr:try:5:0:1:0", "nv:back", "nv:home"]
    labels = [button.text for row in shown(ui).markup.inline_keyboard for button in row]  # type: ignore[union-attr]
    assert labels[0] == "Повторить"


async def test_retry_is_dropped_when_a_message_caused_the_error(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    await handle(AITimeoutError("90 s"), make_update(message=make_message()), fsm_state, ui)

    assert keyboard_callbacks(shown(ui)) == ["nv:back", "nv:home"]


async def test_attached_buttons_are_shown(fsm_state: FSMContext, ui: AsyncMock) -> None:
    error = ChannelNotFoundError(1).with_actions(ErrorAction("Свой путь", "st:open:0:0:1:0"))

    await handle(error, make_update(callback=make_callback()), fsm_state, ui)

    assert keyboard_callbacks(shown(ui)) == [
        "ch:list:0:0:1:0",
        "st:open:0:0:1:0",
        "nv:back",
        "nv:home",
    ]


async def test_not_admin_error_depends_on_where_it_happens(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    @screens.register("S-STEP")
    async def build_step(ctx: ScreenContext) -> Screen:
        return Screen(id="S-STEP", text="Перешлите сообщение:")

    await start_step(fsm_state)
    await handle(BotNotAdminError("Н"), make_update(message=make_message()), fsm_state, ui)
    assert shown(ui).id == "S-STEP", "in a form the step is asked again"
    assert await fsm_state.get_state() == "Form:name"

    ui.reset_mock()
    await handle(
        BotNotAdminError("Н", publishing=True), make_update(callback=make_callback()), fsm_state, ui
    )
    assert shown(ui).id == ERROR_SCREEN_ID, "while publishing it is an error screen"
    assert await fsm_state.get_state() is None


# -------------------------------------------------------------------- the handler itself


async def test_without_a_renderer_the_user_gets_a_plain_message(fsm_state: FSMContext) -> None:
    message = make_message()
    error = ChannelNotFoundError(1)

    handled = await handle(error, make_update(message=message), fsm_state, None)

    assert handled is True
    message.answer.assert_awaited_once_with(error.user_text())


async def test_without_a_renderer_a_button_gets_an_alert(fsm_state: FSMContext) -> None:
    callback = make_callback()
    error = ChannelNotFoundError(1)

    await handle(error, make_update(callback=callback), fsm_state, None)

    callback.answer.assert_awaited_once_with(error.user_text(escape=False), show_alert=True)


async def test_without_a_state_the_user_gets_a_plain_message(ui: AsyncMock) -> None:
    message = make_message()

    await handle(ChannelNotFoundError(1), make_update(message=message), None, ui)

    ui.show.assert_not_awaited()
    message.answer.assert_awaited_once()


async def test_the_handler_survives_a_failing_renderer(
    fsm_state: FSMContext, ui: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    ui.show.side_effect = RuntimeError("telegram is down")
    message = make_message()

    with caplog.at_level(logging.ERROR, logger="bot.handlers.errors"):
        handled = await handle(ChannelNotFoundError(1), make_update(message=message), fsm_state, ui)

    assert handled is True
    assert "The error handler failed" in caplog.text
    message.answer.assert_awaited_once()


async def test_a_failed_renderer_after_a_callback_falls_back_to_a_message(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    ui.show.side_effect = RuntimeError("telegram is down")
    callback = make_callback()
    # The spinner was stopped by the handler already, so Telegram refuses the second answer.
    failing = TelegramAPIError(
        method=AnswerCallbackQuery(callback_query_id="1"), message="query is already answered"
    )
    callback.answer.side_effect = [None, failing]

    await handle(ChannelNotFoundError(1), make_update(callback=callback), fsm_state, ui)

    callback.message.answer.assert_awaited_once()


async def test_answering_a_stale_callback_is_not_an_error(
    fsm_state: FSMContext, ui: AsyncMock
) -> None:
    callback = make_callback()
    callback.answer.side_effect = TelegramAPIError(
        method=AnswerCallbackQuery(callback_query_id="1"), message="query is too old"
    )

    handled = await handle(ChannelNotFoundError(1), make_update(callback=callback), fsm_state, ui)

    assert handled is True
    assert shown(ui).id == ERROR_SCREEN_ID


async def test_updates_without_a_message_or_a_button_are_only_logged(
    fsm_state: FSMContext, ui: AsyncMock, caplog: pytest.LogCaptureFixture
) -> None:
    member = SimpleNamespace(from_user=SimpleNamespace(id=USER_ID))

    with caplog.at_level(logging.INFO, logger="bot.handlers.errors"):
        update = make_update(my_chat_member=member)
        handled = await handle(ChannelNotFoundError(1), update, None, None)

    assert handled is True
    assert len(caplog.records) == 1
