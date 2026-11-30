"""Entry point of the bot process: ``python -m bot``."""

import asyncio
import logging
from typing import Final

from pydantic import ValidationError

from bot import logger as bot_logger
from bot.clock import SystemClock
from bot.config import Settings
from bot.db.engine import create_engine, create_session_factory
from bot.factory import build_bot, build_dispatcher
from bot.lifecycle import check_database

logger = logging.getLogger(__name__)

ALLOWED_UPDATES: Final = ["message", "callback_query", "my_chat_member"]


def format_config_errors(error: ValidationError) -> str:
    """Describe invalid settings without echoing their values (a URL may hold a password)."""
    lines = ["Invalid configuration:"]
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        name = ".".join(str(part) for part in item["loc"]).upper() or "SETTINGS"
        lines.append(f"  {name}: {item['msg']}")
    return "\n".join(lines)


async def run_bot(config: Settings) -> None:
    """Assemble the bot and run long polling until a stop signal arrives."""
    engine = create_engine(config.database_url)
    try:
        await check_database(engine)
        session_factory = create_session_factory(engine)
        bot = build_bot(config)
        dispatcher = build_dispatcher(
            config,
            engine=engine,
            session_factory=session_factory,
            clock=SystemClock(),
        )
        await dispatcher.start_polling(bot, allowed_updates=ALLOWED_UPDATES)
    finally:
        await engine.dispose()


def main() -> None:
    """Load the settings, configure logging and start the bot."""
    try:
        config = Settings()  # type: ignore[call-arg]
    except ValidationError as error:
        raise SystemExit(format_config_errors(error)) from None

    bot_logger.setup(config.log_level, json_logs=config.log_json)
    logger.info("Starting PostedAI (env=%s)", config.env)
    try:
        asyncio.run(run_bot(config))
    except KeyboardInterrupt:
        logger.info("Bot stopped")
