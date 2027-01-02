"""What the stock on the shelf was worth at each month end.

The liability trend says what the depot owed; this says what the containers it holds are
worth in deposit at the rates they were charged. The two together are the book: stock out
and money owed on it, read at the same month ends so a movement in one can be explained
by the other.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.month_ends import month_ends


@dataclass(frozen=True)
class ValuePoint:
    """One month end and what the stock out was worth on it."""

    on: date
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "on": self.on.isoformat(),
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def value_trend(
    connection: sqlite3.Connection, *, upto: date, months: int
) -> tuple[ValuePoint, ...]:
    """What the stock out was worth at each of the last month ends."""
    points: list[ValuePoint] = []
    for end in month_ends(upto, months):
        out = outstanding_as_of(connection, on=end)
        points.append(
            ValuePoint(
                on=end,
                quantity=sum(lot.quantity_outstanding for lot in out),
                value_cents=sum(lot.value_cents() for lot in out),
            )
        )
    return tuple(points)
