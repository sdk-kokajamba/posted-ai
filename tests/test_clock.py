"""Tests for the Clock implementations."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from bot.clock import DEFAULT_FROZEN_NOW, FrozenClock, SystemClock


def test_system_clock_returns_aware_utc_time() -> None:
    before = datetime.now(UTC)
    now = SystemClock().now()
    after = datetime.now(UTC)

    assert now.utcoffset() == timedelta(0)
    assert before <= now <= after


def test_frozen_clock_stands_still() -> None:
    clock = FrozenClock()

    assert clock.now() == DEFAULT_FROZEN_NOW
    assert clock.now() == clock.now()


def test_frozen_clock_starts_at_the_given_moment() -> None:
    moment = datetime(2026, 11, 23, 8, 30, tzinfo=UTC)

    assert FrozenClock(moment).now() == moment


def test_frozen_clock_advances() -> None:
    clock = FrozenClock(datetime(2026, 1, 5, 12, 0, tzinfo=UTC))

    assert clock.advance(timedelta(minutes=90)) == datetime(2026, 1, 5, 13, 30, tzinfo=UTC)
    assert clock.now() == datetime(2026, 1, 5, 13, 30, tzinfo=UTC)


def test_frozen_clock_does_not_advance_backwards() -> None:
    clock = FrozenClock()

    with pytest.raises(ValueError, match="non-negative"):
        clock.advance(timedelta(seconds=-1))

    assert clock.now() == DEFAULT_FROZEN_NOW


def test_frozen_clock_can_jump_to_any_moment() -> None:
    clock = FrozenClock()
    earlier = datetime(2020, 2, 29, 23, 59, tzinfo=UTC)

    clock.set(earlier)

    assert clock.now() == earlier


def test_frozen_clock_converts_to_utc() -> None:
    clock = FrozenClock(datetime(2026, 3, 1, 12, 0, tzinfo=timezone(timedelta(hours=3))))

    assert clock.now() == datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
    assert clock.now().tzinfo is UTC


def test_frozen_clock_rejects_naive_datetimes() -> None:
    naive = datetime(2026, 1, 1, 12, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        FrozenClock(naive)
    with pytest.raises(ValueError, match="timezone-aware"):
        FrozenClock().set(naive)
