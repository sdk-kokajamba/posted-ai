"""Prompt errors."""

from bot.config import Limits
from bot.exceptions.base import DomainError, ErrorAction, ErrorUI
from bot.keyboards.callbacks import PrCb
from bot.keyboards.texts import BTN_CREATE_PROMPT, BTN_TO_PROMPTS


class PromptError(DomainError):
    """Base of prompt errors."""


class PromptNotFoundError(PromptError):
    user_message = "Промпт не найден или уже удалён."

    def __init__(self, prompt_id: object = "") -> None:
        super().__init__(f"Prompt {prompt_id} not found")
        self.prompt_id = prompt_id

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_TO_PROMPTS, PrCb(a="list", p=1).pack())]


class PromptNameTakenError(PromptError):
    user_message = "Промпт с названием «{name}» уже существует. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, name: str) -> None:
        super().__init__("Prompt name is taken")
        self.name = name


class PromptNameInvalidError(PromptError):
    user_message = "Название промпта: от 1 до {limit} символов. Введите другое название."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, limit: int = Limits.NAME_MAX) -> None:
        super().__init__("Prompt name has an invalid length")
        self.limit = limit


class PromptTextEmptyError(PromptError):
    user_message = "Текст промпта пуст. Отправьте текст промпта."
    ui = ErrorUI.REASK
    keep_fsm = True


class PromptTooLongError(PromptError):
    user_message = "Длина текста: {n} символов, лимит {limit}. Сократите текст."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, n: int, limit: int = Limits.PROMPT_MAX) -> None:
        super().__init__(f"Prompt text is too long: {n} > {limit}")
        self.n = n
        self.limit = limit


class PromptDescriptionInvalidError(PromptError):
    user_message = "Описание канала: от 1 до {limit} символов. Введите описание."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, limit: int = Limits.DESCRIPTION_MAX) -> None:
        super().__init__("Channel description has an invalid length")
        self.limit = limit


class PromptRequiredError(PromptError):
    user_message = "Для автопоста нужен хотя бы один промпт. Создайте промпт."

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_CREATE_PROMPT, PrCb(a="new").pack())]
