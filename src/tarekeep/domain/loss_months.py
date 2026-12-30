"""What the pool lost each month, and what it cost.

The loss report reads one stretch. Read month by month, the same figure says whether the
leak is a bad week or a habit: a yard that loses twenty crates in January and two in June
has fixed something, and a yard that loses four every month has not.

The money is the same money the loss report charges - the deposit the lot carried, not
today's price - because the month's figure has to be the one the statement will show.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.losses import losses
from tarekeep.domain.months import recent_months


@dataclass(frozen=True)
class LossMonth:
    """One month of losses: how many left, and what they cost."""

    month: str
    movements: int
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "movements": self.movements,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def loss_months(
    connection: sqlite3.Connection, *, until: date, months: int
) -> tuple[LossMonth, ...]:
    """Each of the last ``months`` months, newest first, with what it lost."""
    found: list[LossMonth] = []
    for label, start, end in recent_months(until, months=months):
        reading = losses(connection, period_start=start, period_end=end)
        found.append(
            LossMonth(
                month=label,
                movements=sum(row.movements for row in reading.rows),
                quantity=reading.quantity,
                value_cents=reading.value_cents,
            )
        )
    return tuple(found)


def worst_month(rows: tuple[LossMonth, ...]) -> LossMonth | None:
    """The month that cost the most, or nothing when no month lost anything."""
    costing = [row for row in rows if row.value_cents or row.quantity]
    if not costing:
        return None
    return max(costing, key=lambda row: row.value_cents)
