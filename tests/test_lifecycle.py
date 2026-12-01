"""Tests for the startup and shutdown steps."""

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from sqlalchemy.ext.asyncio import AsyncEngine

from bot.config import Settings
from bot.lifecycle import (
    ALLOWED_UPDATES,
    BOT_COMMANDS,
    check_database,
    on_shutdown,
    on_startup,
    setup_commands,
)


def make_config(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "bot_token": "123456:ABC-DEF",
        "database_url": "sqlite+aiosqlite:///:memory:",
    }
    return Settings(_env_file=None, **{**values, **overrides})  # type: ignore[arg-type]


def make_bot() -> AsyncMock:
    bot = AsyncMock()
    bot.get_me.return_value = types.User(
        id=1, is_bot=True, first_name="PostedAI", username="posted_ai_bot"
    )
    return bot


def test_allowed_updates_match_the_specification() -> None:
    assert ALLOWED_UPDATES == ["message", "callback_query", "my_chat_member"]


async def test_check_database_passes_when_the_database_answers(bare_engine: AsyncEngine) -> None:
    await check_database(bare_engine)


async def test_check_database_logs_and_reraises_when_the_database_is_down(
    caplog: pytest.LogCaptureFixture,
) -> None:
    engine = MagicMock()
    engine.connect.side_effect = ConnectionRefusedError("down")

    with (
        caplog.at_level(logging.CRITICAL, logger="bot.lifecycle"),
        pytest.raises(ConnectionRefusedError),
    ):
        await check_database(engine)

    assert [record.levelno for record in caplog.records] == [logging.CRITICAL]


def test_command_menu_matches_the_specification() -> None:
    assert [command.command for command in BOT_COMMANDS] == ["start", "menu", "cancel", "help"]
    assert all(command.description for command in BOT_COMMANDS)


async def test_setup_commands_publishes_the_menu() -> None:
    bot = AsyncMock()

    await setup_commands(bot)

    bot.set_my_commands.assert_awaited_once_with(BOT_COMMANDS)


async def test_startup_in_polling_mode_clears_a_stale_webhook() -> None:
    bot = make_bot()

    await on_startup(bot, make_config())

    bot.delete_webhook.assert_awaited_once_with(drop_pending_updates=False)
    bot.set_webhook.assert_not_awaited()
    bot.set_my_commands.assert_awaited_once_with(BOT_COMMANDS)


async def test_startup_in_polling_mode_can_drop_pending_updates() -> None:
    bot = make_bot()

    await on_startup(bot, make_config(drop_pending_updates=True))

    bot.delete_webhook.assert_awaited_once_with(drop_pending_updates=True)


async def test_startup_in_webhook_mode_registers_the_webhook() -> None:
    bot = make_bot()
    config = make_config(
        webhook_base_url="https://bot.example.com",
        webhook_path="/tg",
        webhook_secret="s3cret",
        drop_pending_updates=True,
    )

    await on_startup(bot, config)

    bot.set_webhook.assert_awaited_once_with(
        url="https://bot.example.com/tg",
        secret_token="s3cret",
        allowed_updates=ALLOWED_UPDATES,
        drop_pending_updates=True,
    )
    bot.delete_webhook.assert_not_awaited()
    bot.set_my_commands.assert_awaited_once_with(BOT_COMMANDS)


async def test_shutdown_only_reports(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="bot.lifecycle"):
        await on_shutdown()

    assert "stopped" in caplog.text
