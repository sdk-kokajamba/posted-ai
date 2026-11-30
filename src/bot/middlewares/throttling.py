"""Per-user flood protection (outer middleware on ``dp.update``)."""

import logging
import time
from collections.abc import Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, TelegramObject, Update

from bot.config import Limits
from bot.middlewares.types import Handler

logger = logging.getLogger(__name__)


class ThrottlingMiddleware(BaseMiddleware):
    """Let one update per user through per ``interval`` seconds and drop the rest silently.

    The user gets no message. A dropped ``CallbackQuery`` is answered without text so that the
    loading spinner on the button stops. ``my_chat_member`` updates are never limited: they are
    service events, not user actions. An interval of ``0`` disables the limit.

    State lives in process memory, so with several bot processes use a shared store.
    """

    def __init__(
        self,
        interval: float = Limits.THROTTLE_INTERVAL,
        *,
        max_tracked_users: int = 10_000,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        if interval < 0:
            raise ValueError("interval must not be negative")
        self._interval = interval
        self._max_tracked_users = max_tracked_users
        self._monotonic = monotonic
        self._last_accepted: dict[int, float] = {}

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if self._interval == 0 or not isinstance(event, Update):
            return await handler(event, data)

        user_id, query = self._sender(event)
        if user_id is None:
            return await handler(event, data)

        now = self._monotonic()
        last = self._last_accepted.get(user_id)
        if last is not None and now - last < self._interval:
            logger.debug("Throttled update %s from user %s", event.update_id, user_id)
            if query is not None:
                await self._answer_silently(query)
            return None

        self._last_accepted[user_id] = now
        if len(self._last_accepted) > self._max_tracked_users:
            self._forget_stale(now)
        return await handler(event, data)

    @staticmethod
    def _sender(update: Update) -> tuple[int | None, CallbackQuery | None]:
        """Return the sender of a limited update; ``(None, None)`` for everything else."""
        if update.message is not None and update.message.from_user is not None:
            return update.message.from_user.id, None
        if update.callback_query is not None:
            return update.callback_query.from_user.id, update.callback_query
        return None, None

    @staticmethod
    async def _answer_silently(query: CallbackQuery) -> None:
        try:
            await query.answer()
        except TelegramAPIError:
            # The query is too old or already answered: there is nothing left to stop.
            logger.debug("Could not answer a throttled callback query", exc_info=True)

    def _forget_stale(self, now: float) -> None:
        """Drop users whose last accepted update is older than the interval."""
        self._last_accepted = {
            user_id: accepted
            for user_id, accepted in self._last_accepted.items()
            if now - accepted < self._interval
        }
