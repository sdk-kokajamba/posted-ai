"""Tests for the common commands, called directly with mocked aiogram objects."""

from unittest.mock import AsyncMock

import pytest

from bot.handlers.common import cmd_cancel, cmd_help, cmd_menu, cmd_start
from bot.keyboards.texts import HELP_TEXT, HOME_TEXT, START_STUB_TEXT


@pytest.mark.parametrize(
    ("handler", "expected_text"),
    [(cmd_start, START_STUB_TEXT), (cmd_menu, HOME_TEXT), (cmd_cancel, HOME_TEXT)],
)
async def test_commands_reset_the_form_and_answer(handler: object, expected_text: str) -> None:
    message, state = AsyncMock(), AsyncMock()

    await handler(message, state)  # type: ignore[operator]

    state.clear.assert_awaited_once()
    message.answer.assert_awaited_once_with(expected_text)


async def test_help_answers_with_the_help_text() -> None:
    message = AsyncMock()

    await cmd_help(message)

    message.answer.assert_awaited_once_with(HELP_TEXT)


def test_help_lists_every_registered_command() -> None:
    for command in ("/menu", "/cancel", "/help"):
        assert command in HELP_TEXT
