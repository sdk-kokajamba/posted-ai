"""Tests for the entry point."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from pydantic import ValidationError

from bot import main as bot_main
from bot.config import Settings


@pytest.fixture
def config() -> Settings:
    return Settings(
        _env_file=None,
        bot_token="123456:ABC-DEF",  # type: ignore[arg-type]
        database_url="sqlite+aiosqlite:///:memory:",
    )


def test_allowed_updates_match_the_specification() -> None:
    assert bot_main.ALLOWED_UPDATES == ["message", "callback_query", "my_chat_member"]


def test_config_errors_name_the_variables() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    text = bot_main.format_config_errors(error.value)

    assert text.startswith("Invalid configuration:")
    assert "BOT_TOKEN" in text
    assert "DATABASE_URL" in text


def test_config_errors_do_not_echo_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123456:ABC-DEF")
    monkeypatch.setenv("DATABASE_URL", "mysql://user:hunter2@db/bot")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    text = bot_main.format_config_errors(error.value)

    assert "DATABASE_URL" in text
    assert "hunter2" not in text
    assert "ABC-DEF" not in text


def test_main_exits_with_a_readable_message_on_invalid_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No .env file and no variables: the settings cannot be loaded.
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exit_info:
        bot_main.main()

    assert "BOT_TOKEN" in str(exit_info.value)


async def test_run_bot_starts_polling_with_the_allowed_updates(
    monkeypatch: pytest.MonkeyPatch, config: Settings
) -> None:
    bot, dispatcher = MagicMock(), MagicMock()
    dispatcher.start_polling = AsyncMock()
    monkeypatch.setattr(bot_main, "build_bot", MagicMock(return_value=bot))
    monkeypatch.setattr(bot_main, "build_dispatcher", MagicMock(return_value=dispatcher))

    await bot_main.run_bot(config)

    dispatcher.start_polling.assert_awaited_once_with(bot, allowed_updates=bot_main.ALLOWED_UPDATES)


async def test_run_bot_stops_before_building_the_bot_when_the_database_is_down(
    monkeypatch: pytest.MonkeyPatch, config: Settings
) -> None:
    build_bot = MagicMock()
    monkeypatch.setattr(bot_main, "check_database", AsyncMock(side_effect=ConnectionError("down")))
    monkeypatch.setattr(bot_main, "build_bot", build_bot)

    with pytest.raises(ConnectionError):
        await bot_main.run_bot(config)

    build_bot.assert_not_called()
