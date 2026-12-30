"""The month ends a trend reads, counted back from a day.

Two reports walk the same months: what the stock out was worth and what the cash covered.
They have to agree on which days a month ends on, or their last points describe different
books, so the count lives here.
"""

from __future__ import annotations

from datetime import date, timedelta

MONTHS_IN_YEAR = 12


def month_ends(upto: date, months: int) -> list[date]:
    """The last day of each of the months ending at or before the day given."""
    ends: list[date] = []
    year, month = upto.year, upto.month
    for _ in range(months):
        wraps = month == MONTHS_IN_YEAR
        first_of_next = date(year + wraps, (month % MONTHS_IN_YEAR) + 1, 1)
        ends.append(min(first_of_next - timedelta(days=1), upto))
        month -= 1
        if month == 0:
            month = MONTHS_IN_YEAR
            year -= 1
    return sorted(set(ends))
