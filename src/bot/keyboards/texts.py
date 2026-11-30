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


class MenuButton(StrEnum):
    CREATE_POST = "Создать пост"
    GEN_POST = "Сгенерировать пост"
    MY_POST = "Мои посты"
    CHANNELS = "Каналы"
    PROMPTS = "Промпты"
    SETTINGS = "Настройки"
    AUTOPOST = "Автопостинг"
