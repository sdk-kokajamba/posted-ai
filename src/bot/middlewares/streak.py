"""Counter of repeating errors (placeholder until the error rules are implemented)."""

from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from bot.middlewares.types import Handler


class StreakMiddleware(BaseMiddleware):
    """Will count consecutive identical errors per user (``Limits.ERROR_STREAK_THRESHOLD``).

    Registered as an inner middleware of the ``message`` and ``callback_query`` observers. It
    passes every event through unchanged until the global error handler exists.
    """

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        return await handler(event, data)
