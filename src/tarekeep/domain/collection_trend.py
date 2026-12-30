"""Whether the depot is collecting as fast as it charges, month after month.

One month's ratio says little: a big customer paying late moves it either way. The
same ratio read at each month end is the line that matters, because a yard that slips
from collecting ninety in the hundred to seventy carries the difference for a year
before the balance says anything. The months are read by the same function the single
period report uses, so the two can never disagree about what a month came to.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.collection_rate import CollectionReading, collection_rate
from tarekeep.domain.months import recent_months

# How many months back a trend looks by default: a quarter is the shortest stretch a
# slide shows in, and a year is more than a page wants.
DEFAULT_MONTHS = 6


@dataclass(frozen=True)
class CollectionMonth:
    """One month of the trend, with the reading behind it."""

    month: str
    reading: CollectionReading

    @property
    def charged_cents(self) -> int:
        """Deposit charged in the month."""
        return self.reading.charged_cents

    @property
    def collected_cents(self) -> int:
        """Cash collected in the month."""
        return self.reading.collected_cents

    @property
    def refunded_cents(self) -> int:
        """Deposit money handed back in the month."""
        return self.reading.refunded_cents

    @property
    def rate(self) -> float:
        """The share of the month's charge its collections covered."""
        return self.reading.rate

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "charged_cents": self.charged_cents,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.reading.refunded_cents,
            "rate": round(self.rate, 4),
        }


def collection_trend(
    connection: sqlite3.Connection, *, until: date, months: int = DEFAULT_MONTHS
) -> tuple[CollectionMonth, ...]:
    """Each of the last ``months`` months, newest first, with its collection reading.

    The newest month is read up to ``until`` rather than to its own end: a month still
    running has collected what it has collected, and reading it to a day that has not
    happened would report the month as a collapse.
    """
    return tuple(
        CollectionMonth(
            month=label,
            reading=collection_rate(connection, since=start, until=end),
        )
        for label, start, end in recent_months(until, months=months)
    )
