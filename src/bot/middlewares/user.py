"""Registers the Telegram user and exposes it to handlers (placeholder until ``UserService``)."""

from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from bot.middlewares.types import Handler


class UserMiddleware(BaseMiddleware):
    """Will put ``user``, ``tz``, ``created`` and ``show_digest`` into ``data``.

    It passes every update through unchanged until ``UserService`` exists; its position in the
    chain (after ``ServicesMiddleware``, which provides ``svc``) is already final.
    """

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        return await handler(event, data)
