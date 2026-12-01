"""Channel errors."""

from bot.config import Limits
from bot.exceptions.base import DomainError, ErrorAction, ErrorUI
from bot.keyboards.callbacks import ChCb
from bot.keyboards.texts import BTN_CHECK_RIGHTS, BTN_REBIND_CHANNEL, BTN_TO_CHANNELS


def _to_channels() -> ErrorAction:
    return ErrorAction(BTN_TO_CHANNELS, ChCb(a="list").pack())


class ChannelError(DomainError):
    """Base of channel errors."""


class ChannelNotFoundError(ChannelError):
    user_message = "Канал не найден или уже удалён."

    def __init__(self, channel_id: object = "") -> None:
        super().__init__(f"Channel {channel_id} not found")
        self.channel_id = channel_id

    def default_actions(self) -> list[ErrorAction]:
        return [_to_channels()]


class ChannelLimitReachedError(ChannelError):
    user_message = "Достигнут лимит каналов ({limit}). Удалите один из существующих."

    def __init__(self, limit: int = Limits.MAX_CHANNELS) -> None:
        super().__init__(f"Channel limit {limit} reached")
        self.limit = limit

    def default_actions(self) -> list[ErrorAction]:
        return [_to_channels()]


class ChannelAlreadyExistsError(ChannelError):
    user_message = "Этот канал уже привязан к Вашему аккаунту."
    ui = ErrorUI.REASK
    keep_fsm = True


class ChannelNameTakenError(ChannelError):
    user_message = "Канал с названием «{name}» уже есть. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, name: str) -> None:
        super().__init__("Channel name is taken")
        self.name = name


class ChannelNameInvalidError(ChannelError):
    user_message = "Название канала: от 1 до {limit} символов. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, limit: int = Limits.NAME_MAX) -> None:
        super().__init__("Channel name has an invalid length")
        self.limit = limit


class ChannelForwardInvalidError(ChannelError):
    user_message = "Не удалось определить канал. Перешлите сообщение, опубликованное в канале."
    ui = ErrorUI.REASK
    keep_fsm = True


class BotNotAdminError(ChannelError):
    user_message = (
        "Бот не является администратором канала «{name}» или не может публиковать сообщения. "
        "Назначьте бота администратором с правом публикации и повторите."
    )
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, name: str, *, publishing: bool = False) -> None:
        """``publishing=True`` is for a publication that lost access: a screen, no form."""
        super().__init__("The bot is not an administrator of the channel")
        self.name = name
        if publishing:
            self.ui = ErrorUI.ERR
            self.keep_fsm = False


class UserNotChannelAdminError(ChannelError):
    user_message = (
        "Вы не являетесь администратором канала «{name}». "
        "Привязать канал может только его администратор."
    )
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, name: str) -> None:
        super().__init__("The user is not an administrator of the channel")
        self.name = name


class ChannelUnavailableError(ChannelError):
    user_message = "Канал «{name}» недоступен: {reason}."

    def __init__(self, name: str, reason: str, channel_id: int) -> None:
        super().__init__(f"Channel {channel_id} is unavailable")
        self.name = name
        self.reason = reason
        self.channel_id = channel_id

    def default_actions(self) -> list[ErrorAction]:
        return [
            ErrorAction(BTN_CHECK_RIGHTS, ChCb(a="check", id=self.channel_id).pack()),
            ErrorAction(BTN_REBIND_CHANNEL, ChCb(a="rebind", id=self.channel_id).pack()),
        ]
