"""Builders of the inline keyboards that are shared by all screens."""

from collections.abc import Iterable

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from bot.keyboards.callbacks import NavAction, NavCb
from bot.keyboards.texts import (
    BTN_BACK,
    BTN_CANCEL,
    BTN_HOME,
    BTN_UNSAVED_EXIT,
    BTN_UNSAVED_STAY,
)


def _nav_button(text: str, action: NavAction) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=NavCb(a=action).pack())


def back_home_row() -> list[InlineKeyboardButton]:
    """``[‹ Назад] [В меню]``."""
    return [_nav_button(BTN_BACK, "back"), _nav_button(BTN_HOME, "home")]


def error_keyboard(actions: Iterable[tuple[str, str]]) -> InlineKeyboardMarkup:
    """Keyboard of an error screen: one button per ``(text, callback_data)``, then back/home."""
    rows = [
        [InlineKeyboardButton(text=text, callback_data=callback_data)]
        for text, callback_data in actions
    ]
    rows.append(back_home_row())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def cancel_keyboard() -> InlineKeyboardMarkup:
    """``[Отмена]`` under the step of a form."""
    return InlineKeyboardMarkup(inline_keyboard=[[_nav_button(BTN_CANCEL, "cancel")]])


def unsaved_keyboard() -> InlineKeyboardMarkup:
    """``[Выйти без сохранения] [Продолжить]``."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_nav_button(BTN_UNSAVED_EXIT, "exit")],
            [_nav_button(BTN_UNSAVED_STAY, "stay")],
        ]
    )
