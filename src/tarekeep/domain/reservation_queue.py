"""Promises the customer never came to collect.

A reservation holds stock for a day. When that day passes and the crates are still on the
floor, the promise is not a sale and it is not a cancellation either: it is a pickup that
did not happen, and somebody has to chase it or release the stock. This reads those promises
so the depot can chase the customer before the stock sits out a second week.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date


@dataclass(frozen=True)
class MissedPickup:
    """One open reservation whose pickup day has gone by."""

    reservation_id: str
    party_code: str
    party_name: str
    type_code: str
    quantity: int
    pickup_on: date
    expires_on: date
    days_late: int
    note: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "reservation_id": self.reservation_id,
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "quantity": self.quantity,
            "pickup_on": to_iso_date(self.pickup_on),
            "expires_on": to_iso_date(self.expires_on),
            "days_late": self.days_late,
            "note": self.note,
        }


def missed_pickups(
    connection: sqlite3.Connection, *, today: date, min_days: int = 0
) -> list[MissedPickup]:
    """Open reservations whose pickup day is behind us, the latest first.

    A promise that has not expired yet is still a promise: it is only chased once its own
    pickup day has gone by, which is what ``days_late`` counts from.
    """
    rows = connection.execute(
        """
        SELECT r.id, p.code, p.name, t.code, r.quantity, r.pickup_on, r.expires_on, r.note
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        JOIN container_types AS t ON t.id = r.type_id
        WHERE r.status = 'open' AND r.pickup_on < :today
        ORDER BY r.pickup_on, p.code
        """,
        {"today": to_iso_date(today)},
    ).fetchall()
    out: list[MissedPickup] = []
    for row in rows:
        pickup_on = parse_iso_date(str(row[5]), field="pickup_on")
        late = (today - pickup_on).days
        if late < min_days:
            continue
        out.append(
            MissedPickup(
                reservation_id=str(row[0]),
                party_code=str(row[1]),
                party_name=str(row[2]),
                type_code=str(row[3]),
                quantity=int(row[4]),
                pickup_on=pickup_on,
                expires_on=parse_iso_date(str(row[6]), field="expires_on"),
                days_late=late,
                note=None if row[7] is None else str(row[7]),
            )
        )
    return out
