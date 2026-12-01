"""Settings errors."""

from bot.exceptions.base import DomainError, ErrorUI, shorten


class SettingsError(DomainError):
    """Base of settings errors."""


class TimezoneParseError(SettingsError):
    user_message = (
        "Вы ввели: {raw}. Введите смещение в формате UTC+3 или UTC-05:30 (от UTC-12 до UTC+14)."
    )
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, raw: object) -> None:
        super().__init__(f"Invalid time zone: {shorten(raw)!r}")
        self.raw = shorten(raw)


class ReportTimeParseError(SettingsError):
    user_message = "Вы ввели: {raw}. Введите время в формате ЧЧ:ММ, например 22:00."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, raw: object) -> None:
        super().__init__(f"Invalid report time: {shorten(raw)!r}")
        self.raw = shorten(raw)


class DeleteConfirmationError(SettingsError):
    user_message = "Слово подтверждения введено неверно. Введите УДАЛИТЬ или нажмите «Отмена»."
    ui = ErrorUI.REASK
    keep_fsm = True
