"""Builds the per-update service layer (placeholder until the services exist)."""

from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject

from bot.middlewares.types import Handler


class ServicesMiddleware(BaseMiddleware):
    """Will put ``svc`` (``ServiceBundle``) and ``ui`` (``Renderer``) into ``data``.

    It passes every update through unchanged until the service layer and the renderer are
    introduced; its position in the chain is already final.
    """

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        return await handler(event, data)
