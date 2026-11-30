"""Commands for the bot administrators: every handler of this router requires ``ADMIN_IDS``."""

from aiogram import Router

from bot.filters import IsBotAdmin

router = Router(name="admin")
router.message.filter(IsBotAdmin())
