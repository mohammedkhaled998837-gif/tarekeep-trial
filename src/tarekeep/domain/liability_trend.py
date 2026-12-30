"""The deposit liability month by month, read at each month's end.

A single figure says what is owed now; a row of them says which way the book is
going, and that is the number a depot argues about when it sets next year's price.
Every point is the day reading at that month's last day, so a month already closed
keeps the figure it had: a return entered in January does not rewrite December's
point any more than it rewrites December's statement.
"""

from __future__ import annotations

import calendar
import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.errors import InputError

MAX_MONTHS = 60
MIN_POINTS_FOR_A_CHANGE = 2


@dataclass(frozen=True)
class TrendPoint:
    """What was owed at the end of one month."""

    on: date
    quantity: int
    value_cents: int


@dataclass(frozen=True)
class Trend:
    """Month-end readings, oldest first."""

    points: tuple[TrendPoint, ...]

    @property
    def change_cents(self) -> int:
        """How much the book moved between the first point and the last."""
        if len(self.points) < MIN_POINTS_FOR_A_CHANGE:
            return 0
        return self.points[-1].value_cents - self.points[0].value_cents


def month_ends(*, upto: date, months: int) -> list[date]:
    """The last day of each of the ``months`` months ending with the one holding ``upto``.

    The month that holds ``upto`` has not ended yet, so its point is ``upto`` itself:
    reading a month-end that has not happened would show a figure nobody can check.
    """
    if months < 1:
        raise InputError(
            "months must be at least 1",
            code="input.invalid_months",
            field="months",
            value=months,
        )
    if months > MAX_MONTHS:
        raise InputError(
            f"months must not be more than {MAX_MONTHS}",
            code="input.invalid_months",
            field="months",
            value=months,
        )
    ends: list[date] = []
    year, month = upto.year, upto.month
    for step in range(months):
        index = year * 12 + (month - 1) - step
        point_year, point_month = divmod(index, 12)
        point_month += 1
        last_day = calendar.monthrange(point_year, point_month)[1]
        ends.append(min(date(point_year, point_month, last_day), upto))
    return list(reversed(ends))


def liability_trend(
    connection: sqlite3.Connection,
    *,
    upto: date,
    months: int,
    type_id: str | None = None,
) -> Trend:
    """Read the liability at each month end, for the whole book or one type."""
    points: list[TrendPoint] = []
    for on in month_ends(upto=upto, months=months):
        quantity = 0
        value_cents = 0
        for (_, held_type_id), (held_quantity, held_value) in liability_as_of(
            connection, on=on
        ).items():
            if type_id is not None and held_type_id != type_id:
                continue
            quantity += held_quantity
            value_cents += held_value
        points.append(TrendPoint(on=on, quantity=quantity, value_cents=value_cents))
    return Trend(points=tuple(points))
