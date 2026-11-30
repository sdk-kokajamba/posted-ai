"""Startup and shutdown steps shared by the bot and (later) the scheduler process.

Ownership rule: whoever creates a resource disposes of it. The entry point creates the engine,
so it also disposes of it; the hooks below only prepare Telegram and report the state.
"""

import logging

from aiogram import Bot
from aiogram.types import BotCommand
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from bot.keyboards.texts import (
    CMD_CANCEL_DESC,
    CMD_HELP_DESC,
    CMD_MENU_DESC,
    CMD_START_DESC,
)

logger = logging.getLogger(__name__)

BOT_COMMANDS = [
    BotCommand(command="start", description=CMD_START_DESC),
    BotCommand(command="menu", description=CMD_MENU_DESC),
    BotCommand(command="cancel", description=CMD_CANCEL_DESC),
    BotCommand(command="help", description=CMD_HELP_DESC),
]


async def check_database(engine: AsyncEngine) -> None:
    """Fail fast if the database cannot be reached (``SELECT 1``)."""
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except Exception:
        # The traceback is printed once, by the interpreter, when the exception propagates.
        logger.critical("The database is unreachable: check DATABASE_URL and the database server")
        raise


async def setup_commands(bot: Bot) -> None:
    """Publish the command menu."""
    await bot.set_my_commands(BOT_COMMANDS)


async def on_startup(bot: Bot) -> None:
    """Prepare Telegram right before polling starts."""
    me = await bot.get_me()
    logger.info("Starting @%s (id=%s)", me.username, me.id)

    # Telegram refuses getUpdates while a webhook is registered, for example one left over by
    # an earlier deployment of the same bot token.
    await bot.delete_webhook(drop_pending_updates=False)
    await setup_commands(bot)


async def on_shutdown() -> None:
    """Report the end of polling. The engine is disposed of by the entry point."""
    logger.info("Polling stopped")
