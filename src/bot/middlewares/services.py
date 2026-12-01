"""Builds the per-update objects that handlers use: the renderer (and later the services)."""

from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject, Update

from bot.middlewares.types import Handler
from bot.ui.renderer import Renderer


class ServicesMiddleware(BaseMiddleware):
    """Puts ``ui`` (a :class:`~bot.ui.renderer.Renderer`) into ``data``.

    The renderer needs a message or a button press to answer to, so updates of other kinds
    (``my_chat_member``) get none. The service bundle ``svc`` will be added here once the
    service layer exists.
    """

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Update):
            target = event.message or event.callback_query
            bot, state = data.get("bot"), data.get("state")
            if target is not None and bot is not None and state is not None:
                data["ui"] = Renderer(bot, target, state)
        return await handler(event, data)
