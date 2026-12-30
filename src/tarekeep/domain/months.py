"""The bounds of a month, worked out once.

Two trend reports read a stretch month by month, and a second copy of "where a month
starts and where it ends" is how two pages disagree about the same month. The newest
month is read up to the day asked for rather than to its own end: a month still running
has only the days it has had.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterable, Iterator
from datetime import date

# How many months a fall needs before it can be called one: the newest month and the one
# before it.
MONTHS_TO_COMPARE = 2


def month_start(day: date, *, months_back: int = 0) -> date:
    """The first day of the month ``months_back`` months before the one ``day`` is in."""
    month_index = day.year * 12 + (day.month - 1) - months_back
    return date(month_index // 12, month_index % 12 + 1, 1)


def month_end(day: date) -> date:
    """The last day of the month ``day`` is in."""
    return date(day.year, day.month, calendar.monthrange(day.year, day.month)[1])


def month_label(day: date) -> str:
    """The month as the reports write it: ``2026-03``."""
    return f"{day.year:04d}-{day.month:02d}"


def recent_months(until: date, *, months: int) -> Iterator[tuple[str, date, date]]:
    """Each of the last ``months`` months, newest first, as label, first day and last day.

    The newest month ends on ``until``; every month before it ends on its own last day.
    """
    if months < 1:
        raise ValueError("a stretch needs at least one month")
    for back in range(months):
        start = month_start(until, months_back=back)
        end = month_end(start) if back else until
        yield month_label(start), start, end


def month_totals(points: Iterable[tuple[str, int]]) -> tuple[tuple[str, int], ...]:
    """What each month came to across everything read, the newest month first.

    Each point is a month and the money that month carries; the same month may arrive
    more than once, once per customer or per type.
    """
    totals: dict[str, int] = {}
    for month, cents in points:
        totals[month] = totals.get(month, 0) + cents
    return tuple(sorted(totals.items(), key=lambda item: item[0], reverse=True))


def biggest_fall(points: Iterable[tuple[str, str, int]]) -> tuple[str, int, int] | None:
    """The name whose money fell furthest between the last two months it appears in.

    Each point is a month, the name being read (a customer code, a type code) and the
    money that month carries. Returns the name and the two months' figures, or nothing
    when the stretch holds fewer than two months or nothing fell.
    """
    gathered = list(points)
    months = [month for month, _ in month_totals((month, 0) for month, _, _ in gathered)]
    if len(months) < MONTHS_TO_COMPARE:
        return None
    newest, previous = months[0], months[1]
    by_name: dict[str, dict[str, int]] = {}
    for month, name, cents in gathered:
        if month in (newest, previous):
            by_name.setdefault(name, {})[month] = cents
    falls = [
        (name, values.get(newest, 0), values.get(previous, 0))
        for name, values in by_name.items()
        if values.get(newest, 0) < values.get(previous, 0)
    ]
    if not falls:
        return None
    return min(falls, key=lambda item: item[1] - item[2])
