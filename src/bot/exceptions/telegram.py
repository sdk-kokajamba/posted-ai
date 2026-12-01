"""Errors of the Telegram Bot API, as raised by the gateway and the renderer."""

from bot.exceptions.base import DomainError, ErrorUI, InternalError


class TelegramRateLimitError(DomainError):
    """Telegram asks to wait. A pop-up for a button, an error screen for a message."""

    user_message = "Слишком много запросов. Подождите {seconds} секунд."
    ui = ErrorUI.ALERT
    keep_fsm = True

    def __init__(self, seconds: int) -> None:
        super().__init__(f"Telegram flood control: retry after {seconds} s")
        self.seconds = seconds


class TelegramNetworkError(InternalError):
    """Network failure, timeout or a 5xx answer."""


class TelegramApiError(InternalError):
    """Any other error of the Bot API."""


class TelegramUserBlockedError(InternalError):
    """The user has blocked the bot."""

    ui = ErrorUI.SILENT


class TelegramMessageGoneError(InternalError):
    """The message to delete does not exist any more."""

    ui = ErrorUI.SILENT


class TelegramMessageUndeletableError(InternalError):
    """The message cannot be deleted: too old or no right to do so."""

    ui = ErrorUI.SILENT


class ChannelAccessLostError(InternalError):
    """The bot lost access to a channel; services mark the channel as problematic."""

    ui = ErrorUI.SILENT

    def __init__(self, reason: str = "") -> None:
        super().__init__(f"Channel access lost: {reason}")
        self.reason = reason
