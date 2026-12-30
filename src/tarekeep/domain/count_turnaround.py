"""How long a count stays open from the first line to the close.

A count that takes a morning is a count; one that takes three weeks is a session somebody opened
and forgot, and the ledger reads it as stock nobody has looked at. This measures the stretch from
opening to closing per count, so the ones that never finish are visible before the numbers they
hold go stale.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class CountStretch:
    """One count, and how long it stayed open."""

    session_id: str
    where: str
    opened_on: date
    closed_on: date

    @property
    def days(self) -> int:
        """Days between opening the session and closing it."""
        return (self.closed_on - self.opened_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "session": self.session_id,
            "where": self.where,
            "opened_on": self.opened_on.isoformat(),
            "closed_on": self.closed_on.isoformat(),
            "days": self.days,
        }


def count_stretches(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[CountStretch, ...]:
    """Counts closed in the period, the longest stretch first."""
    rows = connection.execute(
        """
        SELECT c.id, COALESCE(p.name, 'the depot'), c.opened_at, c.closed_at
        FROM count_sessions AS c
        LEFT JOIN parties AS p ON p.id = c.location_party_id
        WHERE c.closed_at IS NOT NULL
          AND date(c.closed_at) >= :since AND date(c.closed_at) <= :until
        ORDER BY julianday(date(c.closed_at)) - julianday(date(c.opened_at)) DESC, c.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        CountStretch(
            session_id=str(row[0]),
            where=str(row[1]),
            opened_on=datetime.fromisoformat(str(row[2])).date(),
            closed_on=datetime.fromisoformat(str(row[3])).date(),
        )
        for row in rows
    )
