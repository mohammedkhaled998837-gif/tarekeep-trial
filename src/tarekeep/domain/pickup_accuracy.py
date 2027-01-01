"""Whether the crates actually left on the day the customer promised.

A promise kept is not the same as a promise kept on time. The desk cares about the second:
a customer who always collects three days late is holding stock the yard had promised to
somebody else, and the difference only shows when the promise day and the day it was
fulfilled are read side by side.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class PickupAccuracy:
    """One customer's promises and how late they were collected."""

    party_code: str
    party_name: str
    kept: int
    on_time: int
    total_late_days: int

    @property
    def share_on_time(self) -> float:
        """The part of the promises collected on their day."""
        return self.on_time / self.kept if self.kept else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "kept": self.kept,
            "on_time": self.on_time,
            "share_on_time": round(self.share_on_time, 4),
            "late_days": self.total_late_days,
        }


def pickup_accuracy(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PickupAccuracy, ...]:
    """Every customer whose promise was kept in the period, the latest first."""
    rows = connection.execute(
        """
        WITH pickups AS (
            SELECT r.party_id,r.pickup_on,COALESCE(m.occurred_on,date(r.closed_at)) AS collected
            FROM reservations r LEFT JOIN movements m ON m.id=r.movement_id
            WHERE r.status='fulfilled' AND r.by_hand=0
        )
        SELECT p.code, p.name, COUNT(*),SUM(r.collected=r.pickup_on),
               SUM(CAST(julianday(r.collected)-julianday(r.pickup_on) AS INTEGER))
        FROM pickups r JOIN parties p ON p.id=r.party_id
        WHERE r.collected BETWEEN :since AND :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        PickupAccuracy(
            party_code=str(row[0]),
            party_name=str(row[1]),
            kept=int(row[2]),
            on_time=int(row[3]),
            total_late_days=int(row[4]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (item.share_on_time, -item.kept, item.party_code))
    return tuple(out)
