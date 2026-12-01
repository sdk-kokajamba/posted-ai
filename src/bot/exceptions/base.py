"""Base exception types: what the user sees, how the UI reacts, how the error is logged.

Every error that may reach a user is a ``BotError``. Subclasses declare ``user_message`` (a
template filled from the attributes of the instance), the UI reaction ``ui`` and whether the
form being filled survives (``keep_fsm``). The single error handler needs nothing else.

Exceptions never carry texts of posts or prompts: details for the log go into ``log_msg``.
"""

import html
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Self

_TELEGRAM_CALLBACK_DATA_LIMIT = 64
_ELLIPSIS = "…"


class ErrorUI(StrEnum):
    """How an error is shown."""

    REASK = "reask"  # error text and the same step again, the form is kept
    ERR = "err"  # a separate error screen with ``[‹ Назад]`` and ``[В меню]``
    ALERT = "alert"  # a pop-up over the pressed button, only for callbacks
    SILENT = "silent"  # nothing is shown, the callback is just answered


@dataclass(frozen=True, slots=True)
class ErrorAction:
    """A contextual button of an error screen.

    ``callback_data`` is a packed callback. ``retry=True`` stands for the callback data of the
    button the user has just pressed (the handler fills it in, or drops the button when the
    error was caused by a message and there is nothing to repeat).
    """

    text: str
    callback_data: str | None = None
    retry: bool = False

    def __post_init__(self) -> None:
        if self.retry == (self.callback_data is not None):
            raise ValueError("An ErrorAction needs either callback_data or retry=True")
        if (
            self.callback_data is not None
            and len(self.callback_data.encode()) > _TELEGRAM_CALLBACK_DATA_LIMIT
        ):
            raise ValueError("callback_data is longer than 64 bytes")


def shorten(value: object, limit: int = 64) -> str:
    """Cut user input to ``limit`` characters so it can be shown and logged safely."""
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + _ELLIPSIS


class BotError(Exception):
    """Base of all errors that reach the global error handler."""

    user_message: str = "Что-то пошло не так. Попробуйте позже."
    ui: ErrorUI = ErrorUI.ERR
    keep_fsm: bool = False

    def __init__(self, log_msg: object = "") -> None:
        super().__init__(log_msg)
        self.log_msg = str(log_msg)
        self._extra_actions: tuple[ErrorAction, ...] = ()

    @property
    def log_level(self) -> int:
        """``INFO`` for ordinary input mistakes, ``WARNING`` for the other domain errors."""
        return logging.INFO if self.ui in (ErrorUI.REASK, ErrorUI.ALERT) else logging.WARNING

    def user_text(self, *, escape: bool = True) -> str:
        """The message for the user: ``user_message`` filled from the attributes.

        Values are escaped for HTML by default; pass ``escape=False`` for plain text such as the
        pop-up of ``callback.answer``.
        """
        values: dict[str, str] = {}
        for name, value in vars(self).items():
            if name.startswith("_") or name == "log_msg":
                continue
            text = str(value)
            values[name] = html.escape(text, quote=False) if escape else text
        return self.user_message.format_map(values)

    def default_actions(self) -> list[ErrorAction]:
        """Contextual buttons that belong to the error itself."""
        return []

    def with_actions(self, *actions: ErrorAction) -> Self:
        """Attach buttons known only to the place that raises the error."""
        self._extra_actions = (*self._extra_actions, *actions)
        return self

    def actions(self) -> list[ErrorAction]:
        """All contextual buttons: the default ones, then the attached ones."""
        return [*self.default_actions(), *self._extra_actions]


class DomainError(BotError):
    """An expected situation: wrong input, a missing entity, a forbidden action."""


class InternalError(BotError):
    """An infrastructure failure or a defect. The user sees a generic text, the log the cause."""

    user_message = "Что-то пошло не так. Мы уже разбираемся, попробуйте позже."

    @property
    def log_level(self) -> int:
        return logging.ERROR
