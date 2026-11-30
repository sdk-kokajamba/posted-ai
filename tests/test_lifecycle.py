"""Tests for the startup and shutdown steps."""

import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from sqlalchemy.ext.asyncio import AsyncEngine

from bot.lifecycle import BOT_COMMANDS, check_database, on_shutdown, on_startup, setup_commands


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


async def test_startup_clears_a_stale_webhook_and_sets_the_commands() -> None:
    bot = AsyncMock()
    bot.get_me.return_value = types.User(
        id=1, is_bot=True, first_name="PostedAI", username="posted_ai_bot"
    )

    await on_startup(bot)

    bot.delete_webhook.assert_awaited_once_with(drop_pending_updates=False)
    bot.set_my_commands.assert_awaited_once_with(BOT_COMMANDS)


async def test_shutdown_only_reports(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="bot.lifecycle"):
        await on_shutdown()

    assert "Polling stopped" in caplog.text
