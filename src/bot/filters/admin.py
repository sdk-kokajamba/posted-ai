"""Bot administrator filter."""

from aiogram.filters import Filter
from aiogram.types import CallbackQuery, Message

from bot.config import Settings


class IsBotAdmin(Filter):
    """Pass only for users listed in ``ADMIN_IDS``.

    ``config`` is injected from the dispatcher workflow data by parameter name.
    """

    async def __call__(self, event: Message | CallbackQuery, config: Settings) -> bool:
        user = event.from_user
        return user is not None and user.id in config.admin_ids
