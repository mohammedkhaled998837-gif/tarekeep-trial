"""How far ahead customers make their promises.

A promise made two days before the pickup is an order; one made six weeks ahead is a
forecast, and the yard holds stock against it either way. This reads the days between the
day a promise was written and the day it was promised for.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Lead:
    """One promise and how far ahead of its pickup day it was made."""

    reservation_id: str
    party_code: str
    made_on: date
    pickup_on: date
    quantity: int

    @property
    def lead_days(self) -> int:
        """How far ahead the promise was made."""
        return (self.pickup_on - self.made_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "reservation": self.reservation_id,
            "party": self.party_code,
            "made_on": self.made_on.isoformat(),
            "pickup_on": self.pickup_on.isoformat(),
            "lead_days": self.lead_days,
            "quantity": self.quantity,
        }


def reservation_leads(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[Lead, ...]:
    """Promises made in the period, the longest lead first."""
    rows = connection.execute(
        """
        SELECT r.id, p.code, r.created_at, r.pickup_on, r.quantity
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        WHERE date(r.created_at) >= :since AND date(r.created_at) <= :until
        ORDER BY julianday(r.pickup_on) - julianday(date(r.created_at)) DESC, r.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        Lead(
            reservation_id=str(row[0]),
            party_code=str(row[1]),
            made_on=datetime.fromisoformat(str(row[2])).date(),
            pickup_on=date.fromisoformat(str(row[3])),
            quantity=int(row[4]),
        )
        for row in rows
    )
