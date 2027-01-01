"""Time sources.

Domain code never reads the wall clock directly. It receives a
:class:`~tarekeep.clock.Clock`, which keeps tests deterministic and keeps the
recorded timestamps of a run coherent with each other.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Protocol, runtime_checkable

from tarekeep.errors import InputError


@runtime_checkable
class Clock(Protocol):
    """A source of the current instant."""

    def now(self) -> datetime:
        """The current instant, timezone-aware and in UTC."""
        ...  # pragma: no cover - protocol declaration


class SystemClock:
    """The machine's clock, normalised to UTC."""

    def now(self) -> datetime:
        return datetime.now(timezone.utc).replace(microsecond=0)


class FixedClock:
    """A clock that stands still until it is told to move."""

    def __init__(self, moment: datetime) -> None:
        self._moment = require_aware(moment)

    def now(self) -> datetime:
        return self._moment

    def advance(self, seconds: float) -> None:
        self._moment = self._moment + timedelta(seconds=seconds)


def require_aware(moment: datetime) -> datetime:
    """Reject naive datetimes; a timestamp without a zone is a guess."""
    if moment.tzinfo is None:
        raise InputError(
            "timestamps must carry a timezone",
            code="input.naive_timestamp",
        )
    return moment.astimezone(timezone.utc).replace(microsecond=0)


def to_timestamp(moment: datetime) -> str:
    """Render an instant as an ISO-8601 UTC string, seconds precision."""
    return require_aware(moment).isoformat()


def from_timestamp(text: str) -> datetime:
    """Parse an ISO-8601 timestamp, refusing anything without a zone."""
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise InputError(
            "timestamp is not ISO-8601",
            code="input.invalid_timestamp",
            value=text,
        ) from exc
    return require_aware(parsed)


def to_iso_date(day: date) -> str:
    """Render a calendar date as ``YYYY-MM-DD``."""
    return day.isoformat()


def parse_iso_date(text: str, *, field: str = "date") -> date:
    """Parse a ``YYYY-MM-DD`` calendar date."""
    try:
        day = date.fromisoformat(text.strip())
        if day.isoformat() != text.strip():
            raise ValueError
        return day
    except ValueError as exc:
        raise InputError(
            f"{field} must be a calendar date written YYYY-MM-DD",
            code="input.invalid_date",
            field=field,
            value=text,
        ) from exc
