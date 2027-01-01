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

from tarekeep.clock import to_iso_date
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
        row = connection.execute(
            """
            SELECT COALESCE(SUM(remaining), 0), COALESCE(SUM(remaining * rate_cents), 0)
            FROM (
                SELECT h.quantity_issued
                       - COALESCE((
                           SELECT SUM(c.quantity)
                           FROM holding_consumptions AS c
                           JOIN movements AS m ON m.id = c.movement_id
                           WHERE c.holding_id = h.id AND m.occurred_on <= :end
                       ), 0) AS remaining,
                       h.rate_cents
                FROM deposit_holdings AS h
                WHERE h.acquired_on <= :end
                  AND (h.closed_on IS NULL OR h.closed_on > :end)
            )
            WHERE remaining > 0
            """,
            {"end": to_iso_date(end)},
        ).fetchone()
        points.append(
            ValuePoint(
                on=end,
                quantity=int(row[0] or 0),
                value_cents=int(row[1] or 0),
            )
        )
    return tuple(points)
