"""Time abstraction: ``Clock`` protocol, ``SystemClock`` for production, ``FrozenClock`` for tests.

All business logic takes the current time from a ``Clock``. Local time of a user is computed
only inside ``Schedule`` and in rendering; everything else works in UTC.
"""

from datetime import UTC, datetime, timedelta
from typing import Final, Protocol

# A Monday at noon: a convenient default for tests.
DEFAULT_FROZEN_NOW: Final = datetime(2026, 1, 5, 12, 0, tzinfo=UTC)


class Clock(Protocol):
    """Source of the current moment."""

    def now(self) -> datetime:
        """Return the current moment as a timezone-aware datetime in UTC."""
        ...


class SystemClock:
    """The real wall clock."""

    def now(self) -> datetime:
        return datetime.now(UTC)


class FrozenClock:
    """A clock that stands still until it is moved explicitly."""

    def __init__(self, now: datetime = DEFAULT_FROZEN_NOW) -> None:
        self._now = _as_utc(now)

    def now(self) -> datetime:
        return self._now

    def set(self, value: datetime) -> None:
        """Jump to ``value`` (a timezone-aware datetime)."""
        self._now = _as_utc(value)

    def advance(self, delta: timedelta) -> datetime:
        """Move forward by ``delta`` and return the new time. Time never goes backwards."""
        if delta < timedelta(0):
            raise ValueError("FrozenClock.advance() requires a non-negative delta; use set()")
        self._now += delta
        return self._now


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("A Clock works with timezone-aware datetimes only")
    return value.astimezone(UTC)
