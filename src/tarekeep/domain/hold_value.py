"""What the open promises are holding back from the shelf.

A promise takes stock off the shelf without taking it out of the yard. The stock is still there
and still counted, but it is spoken for, and the depot needs to know how much of the shelf is
spoken for before it promises anything else.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class HeldValue:
    """One type's open promises and what they hold."""

    type_code: str
    type_name: str
    promises: int
    quantity: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the promised stock would carry in deposit."""
        return self.rate_cents * self.quantity

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "promises": self.promises,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def hold_values(connection: sqlite3.Connection, *, on: date) -> tuple[HeldValue, ...]:
    """Every type with promises standing on the day, the most stock held first.

    A promise stands on a day when it was made on or before it and had not been closed by
    then: a promise kept in July was standing in June, and a promise made in July was not.
    Reading today's open promises against an older day would price a June page with July's
    bookings.
    """
    rows = connection.execute(
        """
        SELECT t.code, t.name, COUNT(*), COALESCE(SUM(r.quantity), 0),
               COALESCE((SELECT dr.deposit_cents FROM deposit_rates AS dr
                         WHERE dr.container_type_id = t.id AND dr.effective_from <= :on
                         ORDER BY dr.effective_from DESC, dr.id DESC LIMIT 1), 0)
        FROM reservations AS r
        JOIN container_types AS t ON t.id = r.type_id
        WHERE substr(r.created_at, 1, 10) <= :on
          AND (r.closed_at IS NULL OR substr(r.closed_at, 1, 10) > :on)
        GROUP BY t.id
        ORDER BY COALESCE(SUM(r.quantity), 0) DESC, t.code
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    return tuple(
        HeldValue(
            type_code=str(row[0]),
            type_name=str(row[1]),
            promises=int(row[2]),
            quantity=int(row[3]),
            rate_cents=int(row[4]),
        )
        for row in rows
    )
