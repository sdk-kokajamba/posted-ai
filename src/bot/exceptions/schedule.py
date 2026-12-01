"""Schedule errors."""

from bot.exceptions.base import DomainError, ErrorUI, shorten


class ScheduleParseError(DomainError):
    user_message = "Не удалось разобрать расписание."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, detail: object = "") -> None:
        super().__init__(shorten(detail))


class ScheduleDayMaskError(ScheduleParseError):
    user_message = "Не удалось определить дни публикации. Выберите хотя бы один день."
    ui = ErrorUI.ALERT


class ScheduleTimeFormatError(ScheduleParseError):
    user_message = (
        "Вы ввели: {raw}. Введите время в формате ЧЧ:ММ или ЧЧ:ММ-ЧЧ:ММ, "
        "например 09:00 или 09:00-18:00."
    )

    def __init__(self, raw: object) -> None:
        super().__init__(f"Invalid time: {shorten(raw)!r}")
        self.raw = shorten(raw)


class ScheduleWindowError(ScheduleParseError):
    user_message = "Начало и конец окна совпадают. Укажите разное время или только одно время."
