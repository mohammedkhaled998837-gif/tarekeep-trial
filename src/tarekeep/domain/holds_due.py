"""Promises whose hold runs out soon.

A promise holds stock off the shelf until the day it lapses. The desk needs the ones
about to lapse, because that is the moment to ring the customer or let the stock go
back into the pool: a hold that lapses quietly is a crate that stood idle for nothing.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

OPEN = "open"


@dataclass(frozen=True)
class DueHold:
    """One open promise whose hold is running out."""

    reservation_id: str
    party_code: str
    type_code: str
    quantity: int
    expires_on: date

    def days_left(self, on: date) -> int:
        """Days before the hold lapses; negative once it has."""
        return (self.expires_on - on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "reservation": self.reservation_id,
            "party": self.party_code,
            "type": self.type_code,
            "quantity": self.quantity,
            "expires_on": self.expires_on.isoformat(),
            "days_left": self.days_left(on),
        }


def holds_due(connection: sqlite3.Connection, *, on: date, within_days: int) -> tuple[DueHold, ...]:
    """The promises standing on the day whose hold lapses within the window, soonest first.

    A promise stands on a day when it had been made and not yet closed: one kept or cancelled
    since was still waiting to be picked up when the list was drawn, and leaving it out would
    tell the counter that a hold nobody is watching had already been dealt with.
    """
    rows = connection.execute(
        """
        SELECT r.id, p.code, t.code, r.quantity, r.expires_on
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        JOIN container_types AS t ON t.id = r.type_id
        WHERE substr(r.created_at, 1, 10) <= :on
          AND (r.closed_at IS NULL OR substr(r.closed_at, 1, 10) > :on)
          AND r.expires_on <= :until
        ORDER BY r.expires_on, p.code, r.id
        """,
        {
            "on": to_iso_date(on),
            "until": to_iso_date(date.fromordinal(on.toordinal() + within_days)),
        },
    ).fetchall()
    return tuple(
        DueHold(
            reservation_id=str(row[0]),
            party_code=str(row[1]),
            type_code=str(row[2]),
            quantity=int(row[3]),
            expires_on=date.fromisoformat(str(row[4])),
        )
        for row in rows
    )
