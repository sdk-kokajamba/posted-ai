"""Tests for the error catalog: every class, its reaction, its text and its buttons."""

import importlib
import logging
import pkgutil
import re

import pytest

import bot.exceptions as exceptions_package
from bot.exceptions.ai import (
    AIBusyError,
    AIContentRejectedError,
    AIEmptyResponseError,
    AIError,
    AITimeoutError,
    AIUnavailableError,
)
from bot.exceptions.autopost import (
    AutoPostFooterTooLongError,
    AutoPostNameInvalidError,
    AutoPostNameTakenError,
    AutoPostNotFoundError,
    AutoPostResumeBlockedError,
)
from bot.exceptions.base import BotError, DomainError, ErrorAction, ErrorUI, InternalError, shorten
from bot.exceptions.channel import (
    BotNotAdminError,
    ChannelAlreadyExistsError,
    ChannelForwardInvalidError,
    ChannelLimitReachedError,
    ChannelNameInvalidError,
    ChannelNameTakenError,
    ChannelNotFoundError,
    ChannelUnavailableError,
    UserNotChannelAdminError,
)
from bot.exceptions.db import DatabaseError, UnmappedConstraintError, UpdateDataValidationError
from bot.exceptions.post import (
    PostCaptionTooLongError,
    PostGenerationFailedError,
    PostInvalidStateError,
    PostMediaInvalidError,
    PostMsgDeleteInvalidError,
    PostNotFoundError,
    PostPubDateParseError,
    PostPubDatePastError,
    PostPublishFailedError,
    PostRegenerationLimitError,
    PostRegenerationUnavailableError,
    PostTextEmptyError,
    PostTextTooLongError,
    PostThemeTooLongError,
)
from bot.exceptions.prompt import (
    PromptDescriptionInvalidError,
    PromptNameInvalidError,
    PromptNameTakenError,
    PromptNotFoundError,
    PromptRequiredError,
    PromptTextEmptyError,
    PromptTooLongError,
)
from bot.exceptions.schedule import (
    ScheduleDayMaskError,
    ScheduleParseError,
    ScheduleTimeFormatError,
    ScheduleWindowError,
)
from bot.exceptions.settings import (
    DeleteConfirmationError,
    ReportTimeParseError,
    TimezoneParseError,
)
from bot.exceptions.telegram import (
    ChannelAccessLostError,
    TelegramApiError,
    TelegramMessageGoneError,
    TelegramMessageUndeletableError,
    TelegramNetworkError,
    TelegramRateLimitError,
    TelegramUserBlockedError,
)
from bot.exceptions.user import UserNotFoundError
from bot.keyboards.callbacks import ChCb, MdCb, PoCb, PrCb

REASK, ERR, ALERT, SILENT = ErrorUI.REASK, ErrorUI.ERR, ErrorUI.ALERT, ErrorUI.SILENT

# (instance, UI reaction, does the form survive)
CATALOG: list[tuple[BotError, ErrorUI, bool]] = [
    (UserNotFoundError(5), ERR, False),
    (ChannelNotFoundError(1), ERR, False),
    (ChannelLimitReachedError(5), ERR, False),
    (ChannelAlreadyExistsError(), REASK, True),
    (ChannelNameTakenError("Новости"), REASK, True),
    (ChannelNameInvalidError(128), REASK, True),
    (ChannelForwardInvalidError(), REASK, True),
    (BotNotAdminError("Новости"), REASK, True),
    (UserNotChannelAdminError("Новости"), REASK, True),
    (ChannelUnavailableError("Новости", "бот удалён из канала", 7), ERR, False),
    (PromptNotFoundError(1), ERR, False),
    (PromptNameTakenError("Анонс"), REASK, True),
    (PromptNameInvalidError(128), REASK, True),
    (PromptTextEmptyError(), REASK, True),
    (PromptTooLongError(4100), REASK, True),
    (PromptDescriptionInvalidError(500), REASK, True),
    (PromptRequiredError(), ERR, False),
    (AutoPostNotFoundError(1), ERR, False),
    (AutoPostNameTakenError("Утро"), REASK, True),
    (AutoPostNameInvalidError(128), REASK, True),
    (AutoPostFooterTooLongError(300), REASK, True),
    (AutoPostResumeBlockedError("Новости", 7), ERR, False),
    (ScheduleParseError("x"), REASK, True),
    (ScheduleDayMaskError("0"), ALERT, True),
    (ScheduleTimeFormatError("25:61"), REASK, True),
    (ScheduleWindowError("09:00-09:00"), REASK, True),
    (PostNotFoundError(1), ERR, False),
    (PostInvalidStateError("опубликован"), ERR, False),
    (PostGenerationFailedError(9), ERR, True),
    (PostTextEmptyError(), REASK, True),
    (PostTextTooLongError(4000), REASK, True),
    (PostCaptionTooLongError(800), REASK, True),
    (PostMediaInvalidError(), REASK, True),
    (PostThemeTooLongError(300), REASK, True),
    (PostPubDateParseError("вчера"), REASK, True),
    (PostPubDatePastError(), REASK, True),
    (PostMsgDeleteInvalidError(47), REASK, True),
    (PostRegenerationLimitError(9), ERR, True),
    (PostRegenerationUnavailableError(9), ERR, True),
    (PostPublishFailedError("Новости", 7), ERR, False),
    (AIError("provider failed"), ERR, True),
    (AITimeoutError("90 s"), ERR, True),
    (AIUnavailableError("503"), ERR, True),
    (AIEmptyResponseError("empty"), ERR, True),
    (AIContentRejectedError("refusal"), ERR, True),
    (AIBusyError("already running"), ALERT, True),
    (TelegramRateLimitError(30), ALERT, True),
    (TelegramNetworkError("timeout"), ERR, False),
    (TelegramApiError("bad request"), ERR, False),
    (TelegramUserBlockedError("blocked"), SILENT, False),
    (TelegramMessageGoneError("gone"), SILENT, False),
    (TelegramMessageUndeletableError("old"), SILENT, False),
    (ChannelAccessLostError("kicked"), SILENT, False),
    (TimezoneParseError("МСК"), REASK, True),
    (ReportTimeParseError("вечером"), REASK, True),
    (DeleteConfirmationError(), REASK, True),
    (DatabaseError("db"), ERR, False),
    (UnmappedConstraintError("c"), ERR, False),
    (UpdateDataValidationError("u"), ERR, False),
    (InternalError("x"), ERR, False),
]

# Classes that only group others and are never raised on their own.
GROUPS = {
    BotError,
    DomainError,
    InternalError,
}
GROUP_NAMES = {
    "UserError",
    "ChannelError",
    "PromptError",
    "AutoPostError",
    "PostError",
    "SettingsError",
}

IDS = [type(error).__name__ for error, _, _ in CATALOG]


def all_exception_classes() -> set[type[BotError]]:
    found: set[type[BotError]] = set()
    for module_info in pkgutil.iter_modules(exceptions_package.__path__):
        module = importlib.import_module(f"bot.exceptions.{module_info.name}")
        for value in vars(module).values():
            is_ours = isinstance(value, type) and value.__module__ == module.__name__
            if is_ours and issubclass(value, BotError):
                found.add(value)
    return found


def test_the_table_covers_every_exception_class() -> None:
    covered = {type(error) for error, _, _ in CATALOG}
    expected = {
        cls
        for cls in all_exception_classes()
        if cls not in GROUPS and cls.__name__ not in GROUP_NAMES
    }

    assert expected - covered == set(), "add these classes to CATALOG"


@pytest.mark.parametrize(("error", "ui", "keep_fsm"), CATALOG, ids=IDS)
def test_reaction_and_form_policy(error: BotError, ui: ErrorUI, keep_fsm: bool) -> None:
    assert error.ui is ui
    assert error.keep_fsm is keep_fsm


@pytest.mark.parametrize("error", [row[0] for row in CATALOG], ids=IDS)
def test_user_text_follows_the_style_rules(error: BotError) -> None:
    text = error.user_text()

    assert text
    assert "{" not in text
    assert "}" not in text
    assert text.endswith("."), text
    assert not re.search(r"\b(Error|Exception|Traceback)\b", text)
    assert not re.search(r"\bты\b|\bтебе\b|\bтвой", text.lower()), "formal address only"
    assert all(ord(char) < 0x1F000 for char in text), "no emoji"


@pytest.mark.parametrize("error", [row[0] for row in CATALOG], ids=IDS)
def test_plain_text_of_an_alert_has_no_html_entities(error: BotError) -> None:
    assert "&amp;" not in error.user_text(escape=False)
    assert "&lt;" not in error.user_text(escape=False)


@pytest.mark.parametrize("error", [row[0] for row in CATALOG], ids=IDS)
def test_buttons_are_valid_callbacks(error: BotError) -> None:
    for action in error.actions():
        assert action.text
        if action.retry:
            assert action.callback_data is None
        else:
            assert action.callback_data is not None
            assert len(action.callback_data.encode()) <= 64


@pytest.mark.parametrize("error", [row[0] for row in CATALOG], ids=IDS)
def test_log_message_does_not_repeat_the_user_text(error: BotError) -> None:
    assert error.log_msg != error.user_text()


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UserNotFoundError(5), "Пользователь не найден. Отправьте /start."),
        (
            ChannelNameTakenError("Новости"),
            "Канал с названием «Новости» уже есть. Введите другое название.",
        ),
        (
            PromptTooLongError(4100),
            "Длина текста: 4100 символов, лимит 4000. Сократите текст.",
        ),
        (
            ScheduleTimeFormatError("25:61"),
            "Вы ввели: 25:61. Введите время в формате ЧЧ:ММ или ЧЧ:ММ-ЧЧ:ММ, "
            "например 09:00 или 09:00-18:00.",
        ),
        (TelegramRateLimitError(30), "Слишком много запросов. Подождите 30 секунд."),
        (
            InternalError("secret details"),
            "Что-то пошло не так. Мы уже разбираемся, попробуйте позже.",
        ),
    ],
)
def test_exact_texts(error: BotError, expected: str) -> None:
    assert error.user_text() == expected


def test_internal_errors_hide_their_details_from_the_user() -> None:
    error = DatabaseError("connection to 10.0.0.5 refused")

    assert "10.0.0.5" not in error.user_text()
    assert error.log_msg == "connection to 10.0.0.5 refused"


def test_user_input_is_escaped_for_html() -> None:
    error = ChannelNameTakenError("<b>Новости</b> & Ко")

    assert error.user_text() == (
        "Канал с названием «&lt;b&gt;Новости&lt;/b&gt; &amp; Ко» уже есть. Введите другое название."
    )
    assert "<b>Новости</b> & Ко" in error.user_text(escape=False)


def test_long_user_input_is_cut() -> None:
    error = ScheduleTimeFormatError("9" * 500)

    assert len(error.raw) == 64
    assert error.raw.endswith("…")
    assert len(error.log_msg) < 100


def test_shorten_keeps_short_values() -> None:
    assert shorten("abc") == "abc"
    assert shorten("x" * 64) == "x" * 64
    assert shorten("x" * 65) == "x" * 63 + "…"
    assert shorten(12345) == "12345"


def test_text_too_long_reports_the_excess() -> None:
    error = PostTextTooLongError(4000)

    assert (error.n, error.limit, error.over) == (4000, 3839, 161)
    assert "161" in error.user_text()


def test_limits_come_from_the_configuration_by_default() -> None:
    assert ChannelLimitReachedError().limit == 5
    assert PromptTooLongError(1).limit == 4000
    assert AutoPostFooterTooLongError(1).limit == 255
    assert PostCaptionTooLongError(1).limit == 767
    assert PostThemeTooLongError(1).limit == 255
    assert PostRegenerationLimitError(1).limit == 3
    assert PostMsgDeleteInvalidError().limit == 47


def test_publishing_variant_of_bot_not_admin_is_an_error_screen() -> None:
    in_form = BotNotAdminError("Новости")
    publishing = BotNotAdminError("Новости", publishing=True)

    assert (in_form.ui, in_form.keep_fsm) == (REASK, True)
    assert (publishing.ui, publishing.keep_fsm) == (ERR, False)
    assert BotNotAdminError("x").ui is REASK, "the class default must not be changed"


def test_error_levels_follow_the_policy() -> None:
    assert ChannelNameTakenError("x").log_level == logging.INFO
    assert ScheduleDayMaskError().log_level == logging.INFO
    assert ChannelNotFoundError().log_level == logging.WARNING
    assert PostPublishFailedError("x", 1).log_level == logging.WARNING
    assert DatabaseError("x").log_level == logging.ERROR
    assert TelegramUserBlockedError("x").log_level == logging.ERROR


def test_channel_unavailable_offers_the_check_and_the_rebind() -> None:
    actions = ChannelUnavailableError("Новости", "бот удалён", 7).actions()

    assert [action.text for action in actions] == ["Проверить права", "Перепривязать канал"]
    assert ChCb.unpack(actions[0].callback_data or "") == ChCb(a="check", id=7)
    assert ChCb.unpack(actions[1].callback_data or "") == ChCb(a="rebind", id=7)


@pytest.mark.parametrize(
    ("error", "button", "expected"),
    [
        (ChannelNotFoundError(1), "К каналам", ChCb(a="list")),
        (ChannelLimitReachedError(), "К каналам", ChCb(a="list")),
        (PromptNotFoundError(1), "К промптам", PrCb(a="list", p=1)),
        (PromptRequiredError(), "Создать промпт", PrCb(a="new")),
        (AutoPostNotFoundError(1), "К каналам", ChCb(a="list")),
        (AutoPostResumeBlockedError("x", 3), "Проверить права", ChCb(a="check", id=3)),
        (PostNotFoundError(1), "К модерации", MdCb(a="entry")),
        (PostInvalidStateError("отклонён"), "К модерации", MdCb(a="entry")),
        (PostGenerationFailedError(9), "Редактировать", MdCb(a="edit", id=9)),
        (PostRegenerationLimitError(9), "Редактировать", MdCb(a="edit", id=9)),
        (PostRegenerationUnavailableError(9), "Редактировать", MdCb(a="edit", id=9)),
        (PostPublishFailedError("x", 7), "К постам", PoCb(a="list", ref=7, v=0)),
    ],
)
def test_contextual_buttons_lead_where_the_catalog_says(
    error: BotError, button: str, expected: object
) -> None:
    (action,) = error.actions()

    assert action.text == button
    assert type(expected).unpack(action.callback_data or "") == expected  # type: ignore[attr-defined]


def test_generation_errors_offer_a_retry_that_repeats_the_pressed_button() -> None:
    retryable = (
        AIError("x"),
        AITimeoutError("x"),
        AIUnavailableError("x"),
        AIEmptyResponseError("x"),
    )
    for error in retryable:
        (action,) = error.actions()
        assert action.text == "Повторить"
        assert action.retry is True


def test_rejected_and_busy_generation_has_nothing_to_retry() -> None:
    assert AIContentRejectedError("x").actions() == []
    assert AIBusyError("x").actions() == []


def test_errors_without_contextual_buttons_have_none() -> None:
    assert UserNotFoundError(1).actions() == []
    assert ChannelNameTakenError("x").actions() == []
    assert InternalError("x").actions() == []


def test_actions_can_be_attached_where_the_error_is_raised() -> None:
    extra = ErrorAction("Повторить", retry=True)

    error = ChannelNotFoundError(1).with_actions(extra)

    assert [action.text for action in error.actions()] == ["К каналам", "Повторить"]
    assert ChannelNotFoundError(1).actions() != error.actions(), "other instances are unaffected"


def test_error_action_needs_exactly_one_target() -> None:
    with pytest.raises(ValueError, match="either"):
        ErrorAction("Кнопка")
    with pytest.raises(ValueError, match="either"):
        ErrorAction("Кнопка", "ch:list", retry=True)


def test_error_action_rejects_callback_data_over_64_bytes() -> None:
    ErrorAction("Кнопка", "x" * 64)

    with pytest.raises(ValueError, match="64"):
        ErrorAction("Кнопка", "x" * 65)


def test_errors_are_ordinary_exceptions_with_a_log_message() -> None:
    error = UserNotFoundError(5)

    assert isinstance(error, Exception)
    assert error.log_msg == "User 5 not found"
    assert str(error) == "User 5 not found"
