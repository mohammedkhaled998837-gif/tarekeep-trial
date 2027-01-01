"""Who keeps their promises and who does not.

The promises report counts a period's promises kept against broken across the whole depot. The
useful version has names on it: this customer promised twelve collections and made ten, that one
promised four and made none. A depot decides who to hold stock for on that record, so it should
be readable per customer rather than as a depot-wide percentage.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class PartyPromises:
    """One customer's promises in a period."""

    party_code: str
    party_name: str
    promised: int
    kept: int
    by_hand: int
    dropped: int
    lapsed: int

    @property
    def share_kept(self) -> float:
        """The part of the promises the customer actually collected."""
        return self.kept / self.promised if self.promised else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "promised": self.promised,
            "kept": self.kept,
            "by_hand": self.by_hand,
            "dropped": self.dropped,
            "lapsed": self.lapsed,
            "share_kept": round(self.share_kept, 4),
        }


def promises_by_party(
    connection: sqlite3.Connection, *, since: date, until: date
) -> list[PartyPromises]:
    """Every customer with a promise in the period, worst record first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(*),
               COALESCE(SUM(CASE WHEN r.status = 'fulfilled' AND r.by_hand=0 THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN r.status = 'cancelled' THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN r.status = 'expired' THEN 1 ELSE 0 END), 0),SUM(r.by_hand)
        FROM reservations AS r
        JOIN parties AS p ON p.id = r.party_id
        WHERE r.pickup_on >= :since AND r.pickup_on <= :until
        GROUP BY p.id
        ORDER BY p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        PartyPromises(
            party_code=str(row[0]),
            party_name=str(row[1]),
            promised=int(row[2]),
            by_hand=int(row[6]),
            kept=int(row[3]),
            dropped=int(row[4]),
            lapsed=int(row[5]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (item.share_kept, -item.promised, item.party_code))
    return out
