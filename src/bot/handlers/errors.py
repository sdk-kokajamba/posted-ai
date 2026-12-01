"""Global error handler, registered on the root ``Dispatcher`` with ``dp.errors``.

It is the only place that decides how an exception reaches the user:

* a ``BotError`` brings its own text, reaction (``ErrorUI``) and form policy (``keep_fsm``);
* anything else is a defect and becomes an ``InternalError`` with the original in ``__cause__``.

The handler never raises: whatever fails while showing the error is logged.
"""

import dataclasses
import logging
from contextlib import suppress

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message, Update
from aiogram.types.error_event import ErrorEvent

from bot.config import Limits
from bot.exceptions.base import BotError, ErrorAction, ErrorUI, InternalError
from bot.keyboards.inline import error_keyboard
from bot.keyboards.texts import ERROR_STREAK_HINT
from bot.logger import log_context
from bot.states.session import SCREEN_KEY, STREAK_KEY, clear_form
from bot.ui.navigation import ERROR_SCREEN_ID, registry
from bot.ui.renderer import Renderer, ScreenRef
from bot.ui.screens import NavMode, RenderMode, Screen, ScreenContext

logger = logging.getLogger(__name__)

# Telegram shows at most 200 characters in the pop-up of ``callback.answer``.
_ALERT_LIMIT = 200


async def on_error(
    event: ErrorEvent,
    bot: Bot,
    ui: Renderer | None = None,
    state: FSMContext | None = None,
) -> bool:
    """Log the exception and show it to the user. Always reports the update as handled."""
    update = event.update
    original = event.exception
    error = original if isinstance(original, BotError) else _wrap_unexpected(original)

    with log_context(user_id=_user_id(update), update_id=update.update_id):
        _log(error, original)
        try:
            await _show(error, update, ui, state)
        except Exception:
            logger.exception("The error handler failed while showing %s", type(error).__name__)
            await _last_resort(error, update)
    return True


def _wrap_unexpected(original: BaseException) -> InternalError:
    error = InternalError(f"Unhandled {type(original).__name__}")
    error.__cause__ = original
    return error


def _user_id(update: Update) -> int | None:
    for part in (update.message, update.callback_query, update.my_chat_member):
        if part is not None and part.from_user is not None:
            return part.from_user.id
    return None


def _log(error: BotError, original: BaseException) -> None:
    """Input mistakes are INFO, other domain errors WARNING, defects ERROR with a traceback."""
    level = error.log_level
    logger.log(
        level,
        "%s: %s",
        type(original).__name__,
        error.log_msg,
        exc_info=original if level >= logging.ERROR else None,
    )


async def _show(
    error: BotError,
    update: Update,
    ui: Renderer | None,
    state: FSMContext | None,
) -> None:
    callback = update.callback_query
    reaction = error.ui
    if reaction is ErrorUI.ALERT and callback is None:
        reaction = ErrorUI.ERR  # a pop-up needs a button to appear over

    if reaction is ErrorUI.SILENT:
        await _answer(callback)
        return
    if reaction is ErrorUI.ALERT:
        await _answer(callback, error.user_text(escape=False)[:_ALERT_LIMIT], alert=True)
        return

    if ui is None or state is None:
        await _last_resort(error, update)  # the failure came before the renderer was built
        return
    await _answer(callback)  # stops the loading spinner of the button

    text = error.user_text()
    if await _streak_count(state) >= Limits.ERROR_STREAK_THRESHOLD:
        text = f"{text}\n{ERROR_STREAK_HINT}"

    if error.keep_fsm is False:
        await clear_form(state)

    if reaction is ErrorUI.REASK:
        screen = await _current_step(state, update)
        if screen is not None:
            await ui.show(_with_error_text(screen, text))
            return

    actions = _resolve_actions(error.actions(), callback)
    await ui.show(
        Screen(
            id=ERROR_SCREEN_ID,
            text=text,
            markup=error_keyboard(actions),
            render=RenderMode.REPLACE,
            nav=NavMode.PUSH,
            error=True,
        )
    )


async def _answer(
    callback: CallbackQuery | None, text: str | None = None, *, alert: bool = False
) -> None:
    if callback is None:
        return
    with suppress(TelegramAPIError):
        await callback.answer(text, show_alert=alert)


async def _streak_count(state: FSMContext) -> int:
    streak = (await state.get_data()).get(STREAK_KEY)
    count = streak.get("count") if isinstance(streak, dict) else None
    return count if isinstance(count, int) else 0


async def _current_step(state: FSMContext, update: Update) -> Screen | None:
    """Rebuild the screen of the step the user is on; ``None`` if that is impossible."""
    reference = ScreenRef.from_raw((await state.get_data()).get(SCREEN_KEY))
    user_id = _user_id(update)
    if reference is None or user_id is None:
        return None
    try:
        return await registry.build(
            reference.id, ScreenContext(state=state, user_id=user_id), reference.args
        )
    except Exception:
        logger.warning("Could not rebuild screen %s", reference.id, exc_info=True)
        return None


def _with_error_text(screen: Screen, error_text: str) -> Screen:
    """The step screen with the error above its text; the error alone if that would not fit."""
    limit = Limits.CAPTION_LIMIT if screen.media is not None else Limits.MESSAGE_LIMIT
    combined = f"{error_text}\n\n{screen.text}"
    return dataclasses.replace(
        screen,
        text=combined if len(combined) <= limit else error_text,
        render=RenderMode.REPLACE,
        nav=NavMode.REPLACE,
        error=False,
    )


def _resolve_actions(
    actions: list[ErrorAction], callback: CallbackQuery | None
) -> list[tuple[str, str]]:
    """Turn actions into buttons. "Retry" repeats the pressed button, or is dropped."""
    buttons: list[tuple[str, str]] = []
    for action in actions:
        if action.retry:
            if callback is not None and callback.data:
                buttons.append((action.text, callback.data))
        elif action.callback_data is not None:
            buttons.append((action.text, action.callback_data))
    return buttons


async def _last_resort(error: BotError, update: Update) -> None:
    """Tell the user something in plain form when the screen machinery is not available."""
    callback = update.callback_query
    with suppress(TelegramAPIError):
        if callback is not None:
            alert = error.user_text(escape=False)[:_ALERT_LIMIT]
            try:
                await callback.answer(alert, show_alert=True)
            except TelegramAPIError:
                # The query was answered already: a message is the only way left.
                if isinstance(callback.message, Message):
                    await callback.message.answer(error.user_text())
        elif update.message is not None:
            await update.message.answer(error.user_text())
