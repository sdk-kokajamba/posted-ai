"""Autopost errors."""

from bot.config import Limits
from bot.exceptions.base import DomainError, ErrorAction, ErrorUI
from bot.keyboards.callbacks import ChCb
from bot.keyboards.texts import BTN_CHECK_RIGHTS, BTN_TO_CHANNELS


class AutoPostError(DomainError):
    """Base of autopost errors."""


class AutoPostNotFoundError(AutoPostError):
    user_message = "Автопост не найден или уже удалён."

    def __init__(self, autopost_id: object = "") -> None:
        super().__init__(f"Autopost {autopost_id} not found")
        self.autopost_id = autopost_id

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_TO_CHANNELS, ChCb(a="list").pack())]


class AutoPostNameTakenError(AutoPostError):
    user_message = "Автопост «{name}» уже есть в этом канале. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, name: str) -> None:
        super().__init__("Autopost name is taken")
        self.name = name


class AutoPostNameInvalidError(AutoPostError):
    user_message = "Название автопоста: от 1 до {limit} символов. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, limit: int = Limits.NAME_MAX) -> None:
        super().__init__("Autopost name has an invalid length")
        self.limit = limit


class AutoPostFooterTooLongError(AutoPostError):
    user_message = "Длина футера: {n} символов, лимит {limit}. Сократите футер."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, n: int, limit: int = Limits.FOOTER_MAX) -> None:
        super().__init__(f"Footer is too long: {n} > {limit}")
        self.n = n
        self.limit = limit


class AutoPostResumeBlockedError(AutoPostError):
    user_message = (
        "Нельзя возобновить автопост: канал «{name}» недоступен. Восстановите доступ к каналу."
    )

    def __init__(self, name: str, channel_id: int) -> None:
        super().__init__(f"Autopost cannot be resumed: channel {channel_id} is unavailable")
        self.name = name
        self.channel_id = channel_id

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_CHECK_RIGHTS, ChCb(a="check", id=self.channel_id).pack())]
