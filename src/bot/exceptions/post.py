"""Post errors."""

from bot.config import Limits
from bot.exceptions.base import DomainError, ErrorAction, ErrorUI, shorten
from bot.keyboards.callbacks import MdCb, PoCb
from bot.keyboards.texts import BTN_EDIT, BTN_TO_MODERATION, BTN_TO_POSTS


def _to_moderation() -> ErrorAction:
    return ErrorAction(BTN_TO_MODERATION, MdCb(a="entry").pack())


def _edit(post_id: int) -> ErrorAction:
    return ErrorAction(BTN_EDIT, MdCb(a="edit", id=post_id).pack())


class PostError(DomainError):
    """Base of post errors."""


class PostNotFoundError(PostError):
    user_message = "Пост не найден или уже удалён."

    def __init__(self, post_id: object = "") -> None:
        super().__init__(f"Post {post_id} not found")
        self.post_id = post_id

    def default_actions(self) -> list[ErrorAction]:
        return [_to_moderation()]


class PostInvalidStateError(PostError):
    user_message = "Действие недоступно: пост уже {status}."

    def __init__(self, status: str) -> None:
        """``status`` is a word for the user, for example "опубликован"."""
        super().__init__(f"Post is in the state {status!r}")
        self.status = status

    def default_actions(self) -> list[ErrorAction]:
        return [_to_moderation()]


class PostGenerationFailedError(PostError):
    user_message = (
        "Текст поста не сгенерирован. Повторите генерацию или отредактируйте текст вручную."
    )
    keep_fsm = True

    def __init__(self, post_id: int) -> None:
        super().__init__(f"Post {post_id} has no generated text")
        self.post_id = post_id

    def default_actions(self) -> list[ErrorAction]:
        return [_edit(self.post_id)]


class PostTextEmptyError(PostError):
    user_message = "Текст поста пуст. Отправьте текст."
    ui = ErrorUI.REASK
    keep_fsm = True


class PostTextTooLongError(PostError):
    user_message = "Длина текста: {n} символов, лимит {limit}. Сократите текст на {over} символов."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, n: int, limit: int = Limits.BODY_MAX) -> None:
        super().__init__(f"Post text is too long: {n} > {limit}")
        self.n = n
        self.limit = limit
        self.over = n - limit


class PostCaptionTooLongError(PostError):
    user_message = (
        "Подпись к медиа: {n} символов, лимит {limit}. Сократите текст или уберите медиа."
    )
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, n: int, limit: int = Limits.BODY_CAPTION_MAX) -> None:
        super().__init__(f"Post caption is too long: {n} > {limit}")
        self.n = n
        self.limit = limit


class PostMediaInvalidError(PostError):
    user_message = (
        "Поддерживается одна фотография или одно видео. Отправьте файл без группировки в альбом."
    )
    ui = ErrorUI.REASK
    keep_fsm = True


class PostThemeTooLongError(PostError):
    user_message = "Длина темы: {n} символов, лимит {limit}. Сократите тему."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, n: int, limit: int = Limits.THEME_MAX) -> None:
        super().__init__(f"Post theme is too long: {n} > {limit}")
        self.n = n
        self.limit = limit


class PostPubDateParseError(PostError):
    user_message = (
        "Вы ввели: {raw}. Введите дату и время в формате ДД.ММ ЧЧ:ММ, например 15.01 14:30."
    )
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, raw: object) -> None:
        super().__init__(f"Invalid publication date: {shorten(raw)!r}")
        self.raw = shorten(raw)


class PostPubDatePastError(PostError):
    user_message = "Время публикации уже прошло. Укажите будущее время."
    ui = ErrorUI.REASK
    keep_fsm = True


class PostMsgDeleteInvalidError(PostError):
    user_message = "Укажите число часов от 1 до {limit}."
    ui = ErrorUI.REASK
    keep_fsm = True

    def __init__(self, limit: int = Limits.MSG_DELETE_MAX_H) -> None:
        super().__init__("Invalid auto-delete delay")
        self.limit = limit


class PostRegenerationLimitError(PostError):
    user_message = "Лимит перегенераций исчерпан ({limit}). Отредактируйте текст вручную."
    keep_fsm = True

    def __init__(self, post_id: int, limit: int = Limits.REGEN_LIMIT) -> None:
        super().__init__(f"Post {post_id} reached the regeneration limit")
        self.post_id = post_id
        self.limit = limit

    def default_actions(self) -> list[ErrorAction]:
        return [_edit(self.post_id)]


class PostRegenerationUnavailableError(PostError):
    user_message = (
        "Перегенерация недоступна: пост не связан с автопостом. Отредактируйте текст вручную."
    )
    keep_fsm = True

    def __init__(self, post_id: int) -> None:
        super().__init__(f"Post {post_id} has no autopost to regenerate from")
        self.post_id = post_id

    def default_actions(self) -> list[ErrorAction]:
        return [_edit(self.post_id)]


class PostPublishFailedError(PostError):
    user_message = (
        "Не удалось опубликовать пост в канале «{name}». "
        "Пост сохранён, публикация будет повторена автоматически."
    )

    def __init__(self, name: str, channel_id: int) -> None:
        super().__init__(f"Publication to channel {channel_id} failed")
        self.name = name
        self.channel_id = channel_id

    def default_actions(self) -> list[ErrorAction]:
        return [ErrorAction(BTN_TO_POSTS, PoCb(a="list", ref=self.channel_id, v=0).pack())]
