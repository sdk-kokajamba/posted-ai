"""Errors of the text generation (AI) layer."""

from bot.exceptions.base import DomainError, ErrorAction, ErrorUI
from bot.keyboards.texts import BTN_RETRY


class AIError(DomainError):
    """Base of generation errors; the form is kept and the user may try again."""

    user_message = "Не удалось сгенерировать текст. Повторите попытку."
    keep_fsm = True

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_RETRY, retry=True)]


class AITimeoutError(AIError):
    user_message = "Генерация заняла слишком много времени. Повторите попытку."


class AIUnavailableError(AIError):
    user_message = "Сервис генерации временно недоступен. Повторите попытку позже."


class AIEmptyResponseError(AIError):
    user_message = "Сервис генерации вернул пустой ответ. Повторите попытку."


class AIContentRejectedError(AIError):
    user_message = "Сервис генерации отклонил запрос. Измените промпт и повторите попытку."

    def default_actions(self) -> list[ErrorAction]:
        return []  # repeating the same request makes no sense


class AIBusyError(AIError):
    user_message = "Генерация уже выполняется. Дождитесь результата."
    ui = ErrorUI.ALERT

    def default_actions(self) -> list[ErrorAction]:
        return []
