"""Per-update database session."""

import logging
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from bot.middlewares.types import Handler

logger = logging.getLogger(__name__)


class DbMiddleware(BaseMiddleware):
    """Open an ``AsyncSession`` for each update and hand it over as ``session``.

    The middleware never commits. The transaction boundary belongs to the services: one public
    mutating service method is one transaction. Whatever is left uncommitted when the update has
    been processed (or has failed) is rolled back, and the session is always closed.
    """

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def __call__(
        self,
        handler: Handler,
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        session = self._session_factory()
        data["session"] = session
        try:
            return await handler(event, data)
        finally:
            try:
                if session.in_transaction():
                    await session.rollback()
            except Exception:
                # A broken connection must not hide the original exception of the handler.
                logger.warning("Rollback of the update session failed", exc_info=True)
            finally:
                await session.close()
