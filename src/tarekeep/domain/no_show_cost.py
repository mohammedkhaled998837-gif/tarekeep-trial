"""What the promises nobody collected were worth holding.

A promise that lapses cost the yard something even though no money changed hands: the stock
stood off the shelf for a customer who did not come. This reads the lapsed promises per type
with what the deposit on that stock would have been, so the cost has a number.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class NoShowCost:
    """One type's lapsed promises and what they held."""

    type_code: str
    type_name: str
    lapsed: int
    quantity: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the stock held would have carried in deposit."""
        return self.rate_cents * self.quantity

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "lapsed": self.lapsed,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def no_show_costs(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[NoShowCost, ...]:
    """Lapsed promises by type over the period, the most stock first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name, COUNT(*), COALESCE(SUM(r.quantity), 0),
               COALESCE((SELECT dr.deposit_cents FROM deposit_rates AS dr
                         WHERE dr.container_type_id = t.id AND dr.effective_from <= :until
                         ORDER BY dr.effective_from DESC, dr.id DESC LIMIT 1), 0)
        FROM reservations AS r
        JOIN container_types AS t ON t.id = r.type_id
        WHERE r.status = 'expired'
          AND date(r.closed_at) >= :since AND date(r.closed_at) <= :until
        GROUP BY t.id
        ORDER BY COALESCE(SUM(r.quantity), 0) DESC, t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        NoShowCost(
            type_code=str(row[0]),
            type_name=str(row[1]),
            lapsed=int(row[2]),
            quantity=int(row[3]),
            rate_cents=int(row[4]),
        )
        for row in rows
    )
