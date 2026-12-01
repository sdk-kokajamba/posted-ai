"""All user-facing texts and button labels.

Tone: formal, addressing the user as "Вы"; no emoji. Allowed symbols: ✓ ✗ → ← · ⚠ ‹ › … and ─.
"""

from enum import StrEnum

# Descriptions of the bot commands in the Telegram command menu
CMD_START_DESC = "Запуск бота"
CMD_MENU_DESC = "Главное меню"
CMD_CANCEL_DESC = "Отменить текущее действие"
CMD_HELP_DESC = "Справка"

HOME_TEXT = "Главное меню."

START_STUB_TEXT = "PostedAI запущен. Разделы бота станут доступны на следующих этапах разработки."

HELP_TEXT = (
    "PostedAI генерирует посты для Ваших Telegram-каналов по расписанию "
    "и публикует их после Вашей проверки.\n"
    "Каналы — привязка каналов, автопосты и посты.\n"
    "Промпты — шаблоны текста для генерации.\n"
    "Модерация — проверка сгенерированных постов перед публикацией.\n"
    "Настройки — часовой пояс, дневной отчёт, остановка автопостов.\n"
    "Команды: /menu — главное меню · /cancel — отменить текущее действие · /help — справка."
)


# Standard buttons
BTN_BACK = "‹ Назад"
BTN_HOME = "В меню"
BTN_CANCEL = "Отмена"
BTN_RETRY = "Повторить"

# Buttons of the error screens
BTN_TO_CHANNELS = "К каналам"
BTN_TO_PROMPTS = "К промптам"
BTN_CREATE_PROMPT = "Создать промпт"
BTN_CHECK_RIGHTS = "Проверить права"
BTN_REBIND_CHANNEL = "Перепривязать канал"
BTN_TO_MODERATION = "К модерации"
BTN_TO_POSTS = "К постам"
BTN_EDIT = "Редактировать"

# Leaving a form with unsaved changes (S-UNSAVED)
UNSAVED_TEXT = "Есть несохранённые изменения. Выйти без сохранения?"
BTN_UNSAVED_EXIT = "Выйти без сохранения"
BTN_UNSAVED_STAY = "Продолжить"

# Added to an error text when the same error repeats several times in a row
ERROR_STREAK_HINT = "Если повторяется, попробуйте позже."


class MenuButton(StrEnum):
    CREATE_POST = "Создать пост"
    GEN_POST = "Сгенерировать пост"
    MY_POST = "Мои посты"
    CHANNELS = "Каналы"
    PROMPTS = "Промпты"
    SETTINGS = "Настройки"
    AUTOPOST = "Автопостинг"
