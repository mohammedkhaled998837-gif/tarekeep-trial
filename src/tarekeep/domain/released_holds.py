"""Stock that came back into the pool because a promise let go.

A promise that is cancelled or allowed to lapse hands its stock back. How much comes back
and who let it go is the other half of the promise record: it tells the desk whether the
shelf is being held for customers who never come, and which ones to ring next time.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class ReleasedHold:
    """One customer's promises that let go in the period."""

    party_code: str
    party_name: str
    released: int
    quantity: int
    cancelled: int
    lapsed: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "released": self.released,
            "quantity": self.quantity,
            "cancelled": self.cancelled,
            "lapsed": self.lapsed,
        }


def released_holds(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ReleasedHold, ...]:
    """Every customer whose holds let go in the period, the most stock first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(*), COALESCE(SUM(r.quantity), 0),
               COALESCE(SUM(CASE WHEN r.status = 'cancelled' THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN r.status = 'expired' THEN 1 ELSE 0 END), 0)
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        WHERE r.status IN ('cancelled', 'expired')
          AND date(r.closed_at) >= :since AND date(r.closed_at) <= :until
        GROUP BY p.id
        ORDER BY COALESCE(SUM(r.quantity), 0) DESC, p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        ReleasedHold(
            party_code=str(row[0]),
            party_name=str(row[1]),
            released=int(row[2]),
            quantity=int(row[3]),
            cancelled=int(row[4]),
            lapsed=int(row[5]),
        )
        for row in rows
    )
