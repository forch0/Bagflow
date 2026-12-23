"""Clock abstraction (spec 01 §5.5): all deadlines derive from an injectable clock."""

from datetime import UTC, datetime, timedelta


class Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class SystemClock(Clock):
    pass


class FixedClock(Clock):
    """Deterministic clock for tests and simulation."""

    def __init__(self, start: datetime):
        self._now = start.astimezone(UTC) if start.tzinfo else start.replace(tzinfo=UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta

    def set(self, when: datetime) -> None:
        self._now = when.astimezone(UTC) if when.tzinfo else when.replace(tzinfo=UTC)


def utcnow() -> datetime:
    return datetime.now(UTC)


_default_clock: Clock = SystemClock()


def get_clock() -> Clock:
    return _default_clock


def set_clock(clock: Clock) -> None:
    """Swap the process clock (tests/simulation only)."""
    global _default_clock
    _default_clock = clock
