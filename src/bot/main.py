"""Entry point of the bot process: ``python -m bot``.

Updates are received with long polling by default, or through a webhook when
``WEBHOOK_BASE_URL`` is set.
"""

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from bot import logger as bot_logger
from bot.clock import SystemClock
from bot.config import Settings
from bot.db.engine import create_engine, create_session_factory
from bot.factory import build_bot, build_dispatcher
from bot.lifecycle import ALLOWED_UPDATES, check_database

logger = logging.getLogger(__name__)


def format_config_errors(error: ValidationError) -> str:
    """Describe invalid settings without echoing their values (a URL may hold a password)."""
    lines = ["Invalid configuration:"]
    for item in error.errors(include_url=False, include_context=False, include_input=False):
        name = ".".join(str(part) for part in item["loc"]).upper() or "SETTINGS"
        lines.append(f"  {name}: {item['msg']}")
    return "\n".join(lines)


async def _assemble(config: Settings) -> tuple[AsyncEngine, Bot, Dispatcher]:
    """Create the engine, the bot and the dispatcher; the caller disposes of the engine.

    The database is checked first, so a broken ``DATABASE_URL`` stops the process before
    anything else is created.
    """
    engine = create_engine(config.database_url)
    try:
        await check_database(engine)
        bot = build_bot(config)
        dispatcher = build_dispatcher(
            config,
            engine=engine,
            session_factory=create_session_factory(engine),
            clock=SystemClock(),
        )
    except BaseException:
        await engine.dispose()
        raise
    return engine, bot, dispatcher


async def run_polling(config: Settings) -> None:
    """Receive updates with long polling until a stop signal arrives."""
    engine, bot, dispatcher = await _assemble(config)
    try:
        await dispatcher.start_polling(bot, allowed_updates=ALLOWED_UPDATES)
    finally:
        await engine.dispose()


async def healthcheck(_: web.Request) -> web.Response:
    """Liveness probe for container orchestrators (webhook mode only)."""
    return web.json_response({"status": "ok"})


async def create_web_app(config: Settings) -> web.Application:
    """Build the aiohttp application that receives Telegram webhook calls."""
    engine, bot, dispatcher = await _assemble(config)
    secret = config.webhook_secret

    async def dispose_engine(_: web.Application) -> None:
        await engine.dispose()

    app = web.Application()
    app.router.add_get("/health", healthcheck)
    SimpleRequestHandler(
        dispatcher=dispatcher,
        bot=bot,
        secret_token=secret.get_secret_value() if secret else None,
    ).register(app, path=config.webhook_path)
    # Runs the dispatcher startup/shutdown hooks together with the web application.
    setup_application(app, dispatcher, bot=bot)
    app.on_cleanup.append(dispose_engine)
    return app


def main() -> None:
    """Load the settings, configure logging and start the bot in the selected mode."""
    try:
        config = Settings()  # type: ignore[call-arg]
    except ValidationError as error:
        raise SystemExit(format_config_errors(error)) from None

    bot_logger.setup(config.log_level, json_logs=config.log_json)
    logger.info("Starting PostedAI (env=%s)", config.env)
    try:
        if config.webhook_enabled:
            web.run_app(
                create_web_app(config),
                host=config.web_host,
                port=config.web_port,
                print=None,
            )
        else:
            asyncio.run(run_polling(config))
    except KeyboardInterrupt:
        logger.info("Bot stopped")
