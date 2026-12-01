"""Counter of the same error repeating several times in a row."""

import logging
from typing import Any

from aiogram import BaseMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.types import TelegramObject

from bot.middlewares.types import Handler
from bot.states.session import STREAK_KEY

logger = logging.getLogger(__name__)


class StreakMiddleware(BaseMiddleware):
    """Keeps ``{"error": <class name>, "count": n}`` under the ``streak`` FSM key.

    Registered as an inner middleware of ``message`` and ``callback_query``, so it wraps the
    handler call only. A failing handler raises the counter of its error class (or starts it
    at 1 when the class differs from the previous one) and the exception goes on to the error
    handler, which shows a hint once the count reaches ``Limits.ERROR_STREAK_THRESHOLD``. A
    successful handler removes the key.
    """

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        state: FSMContext | None = data.get("state")
        try:
            result = await handler(event, data)
        except Exception as exc:
            if state is not None:
                await self._record_failure(state, exc)
            raise
        if state is not None:
            await self._reset(state)
        return result

    @staticmethod
    async def _record_failure(state: FSMContext, exc: Exception) -> None:
        try:
            streak = (await state.get_data()).get(STREAK_KEY)
            name = type(exc).__name__
            same = isinstance(streak, dict) and streak.get("error") == name
            count = streak.get("count", 0) + 1 if same and isinstance(streak, dict) else 1
            await state.update_data({STREAK_KEY: {"error": name, "count": count}})
        except Exception:
            # Bookkeeping must never hide the error that is being handled.
            logger.warning("Could not update the error streak", exc_info=True)

    @staticmethod
    async def _reset(state: FSMContext) -> None:
        try:
            data = await state.get_data()
            if STREAK_KEY in data:
                del data[STREAK_KEY]
                await state.set_data(data)
        except Exception:
            logger.warning("Could not reset the error streak", exc_info=True)
