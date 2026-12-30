"""How much stock was sitting too long, month after month.

The late-return report names the lots to chase today. Read at each month end, the same
reading says whether the chasing is working: a yard whose overdue stock halves over a
quarter is winning, and one where it doubles has a promise problem rather than a
customer problem.

The stock is read as of each month end, not as it stands now, so a month that was cleared
in April still reads as it did in March.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.ageing import rows as ageing_rows
from tarekeep.domain.months import recent_months

# What the late-return report calls late when nobody says otherwise.
DEFAULT_OVER_DAYS = 30


@dataclass(frozen=True)
class LateMonth:
    """One month end: how many lots were overdue, and what they carried."""

    month: str
    lots: int
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "lots": self.lots,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def late_months(
    connection: sqlite3.Connection,
    *,
    until: date,
    months: int,
    over_days: int = DEFAULT_OVER_DAYS,
) -> tuple[LateMonth, ...]:
    """Each of the last ``months`` month ends, newest first, with what was overdue."""
    found: list[LateMonth] = []
    for label, _start, end in recent_months(until, months=months):
        overdue = [row for row in ageing_rows(connection, as_of=end) if row.age_days > over_days]
        found.append(
            LateMonth(
                month=label,
                lots=len(overdue),
                quantity=sum(row.quantity for row in overdue),
                value_cents=sum(row.value_cents for row in overdue),
            )
        )
    return tuple(found)


def heaviest_month(rows: tuple[LateMonth, ...]) -> LateMonth | None:
    """The month end that carried the most overdue stock, or nothing when none did."""
    carrying = [row for row in rows if row.quantity]
    if not carrying:
        return None
    return max(carrying, key=lambda row: row.quantity)
