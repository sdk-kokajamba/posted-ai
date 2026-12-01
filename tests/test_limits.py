"""Tests for the Limits constants."""

from datetime import timedelta

import pytest

from bot.config import Limits


def test_body_limits_leave_room_for_the_footer_and_the_separator() -> None:
    assert Limits.BODY_MAX == 3839
    assert Limits.BODY_CAPTION_MAX == 767
    # A body of maximum length plus separator plus footer exactly fills a message / caption.
    assert Limits.BODY_MAX + Limits.BODY_SEP + Limits.FOOTER_MAX == Limits.MESSAGE_LIMIT == 4096
    assert (
        Limits.BODY_CAPTION_MAX + Limits.BODY_SEP + Limits.FOOTER_MAX
        == Limits.CAPTION_LIMIT
        == 1024
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MAX_CHANNELS", 5),
        ("NAME_MAX", 128),
        ("PROMPT_MAX", 4000),
        ("FOOTER_MAX", 255),
        ("THEME_MAX", 255),
        ("THEME_DEFAULT_LEN", 80),
        ("DESCRIPTION_MAX", 500),
        ("BODY_SEP", 2),
        ("MSG_DELETE_MAX_H", 47),
        ("MSG_DELETE_PRESETS", (1, 6, 24, 47)),
        ("REGEN_LIMIT", 3),
        ("PAGE_SIZE", 6),
        ("GENERATION_LEAD", timedelta(minutes=90)),
        ("MIN_MODERATION_LEAD", timedelta(minutes=15)),
        ("PUBLISH_GRACE", timedelta(minutes=30)),
        ("GEN_ATTEMPTS", 3),
        ("GEN_BACKOFF", (timedelta(seconds=5), timedelta(seconds=20))),
        ("PUBLISH_ATTEMPTS", 3),
        ("PUBLISH_BACKOFF", (timedelta(seconds=30), timedelta(seconds=120))),
        ("GEN_CONCURRENCY", 3),
        ("AI_OUTER_TIMEOUT", 90.0),
        ("STALE_MODER_DAYS", 7),
        ("DIGEST_AFTER_DAYS", 7),
        ("MODER_PUSH_QUIET", timedelta(minutes=60)),
        ("REPORT_DEFAULT_MINUTE", 1320),
        ("REPORT_LATE_LIMIT", 120),
        ("REPORT_LINKS_CAP", 25),
        ("THROTTLE_INTERVAL", 0.5),
        ("ERROR_STREAK_THRESHOLD", 3),
        ("DEFAULT_TIMEZONE", "Europe/Moscow"),
    ],
)
def test_values_match_the_specification(name: str, value: object) -> None:
    assert getattr(Limits, name) == value


def test_backoff_has_one_delay_between_each_pair_of_attempts() -> None:
    assert len(Limits.GEN_BACKOFF) == Limits.GEN_ATTEMPTS - 1
    assert len(Limits.PUBLISH_BACKOFF) == Limits.PUBLISH_ATTEMPTS - 1


def test_backoff_grows() -> None:
    assert list(Limits.GEN_BACKOFF) == sorted(Limits.GEN_BACKOFF)
    assert list(Limits.PUBLISH_BACKOFF) == sorted(Limits.PUBLISH_BACKOFF)


def test_auto_delete_presets_fit_the_telegram_window() -> None:
    assert max(Limits.MSG_DELETE_PRESETS) == Limits.MSG_DELETE_MAX_H
    assert list(Limits.MSG_DELETE_PRESETS) == sorted(Limits.MSG_DELETE_PRESETS)


def test_default_report_time_is_22_00() -> None:
    assert divmod(Limits.REPORT_DEFAULT_MINUTE, 60) == (22, 0)


def test_time_windows_are_consistent() -> None:
    assert timedelta(0) < Limits.PUBLISH_GRACE
    assert Limits.GENERATION_LEAD > Limits.MIN_MODERATION_LEAD


def test_attributes_cannot_be_changed() -> None:
    with pytest.raises(AttributeError):
        Limits.MAX_CHANNELS = 6  # type: ignore[misc]
    with pytest.raises(AttributeError):
        del Limits.MAX_CHANNELS  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        Limits.NEW_LIMIT = 1  # type: ignore[attr-defined]

    assert Limits.MAX_CHANNELS == 5
    assert not hasattr(Limits, "NEW_LIMIT")


def test_class_cannot_be_instantiated() -> None:
    with pytest.raises(TypeError):
        Limits()
