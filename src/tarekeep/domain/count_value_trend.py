"""What the counts found, month after month, in money.

One month's variance is a site having a bad week. The same figure read month after
month says whether the yard is losing the same crates every time or found the cause.
The months are valued by the same reading the single period report uses, so the two
cannot disagree about what a month came to.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.count_value import count_values
from tarekeep.domain.months import recent_months

# How many months back a trend looks by default: the same quarter the cash trend reads.
DEFAULT_MONTHS = 6


@dataclass(frozen=True)
class CountValueMonth:
    """One month of count variances, valued: short and long are both positive."""

    month: str
    lines: int
    short_cents: int
    long_cents: int

    @property
    def net_cents(self) -> int:
        """What the month came to: what was found extra less what went missing."""
        return self.long_cents - self.short_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "lines": self.lines,
            "short_cents": self.short_cents,
            "long_cents": self.long_cents,
            "net_cents": self.net_cents,
        }


def count_value_trend(
    connection: sqlite3.Connection, *, until: date, months: int = DEFAULT_MONTHS
) -> tuple[CountValueMonth, ...]:
    """Each of the last ``months`` months, newest first, with what its counts found."""
    found: list[CountValueMonth] = []
    for label, start, end in recent_months(until, months=months):
        readings = count_values(connection, since=start, until=end)
        found.append(
            CountValueMonth(
                month=label,
                lines=len(readings),
                short_cents=sum(-item.value_cents for item in readings if item.value_cents < 0),
                long_cents=sum(item.value_cents for item in readings if item.value_cents > 0),
            )
        )
    return tuple(found)
