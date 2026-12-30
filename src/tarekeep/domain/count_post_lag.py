"""How long a count sits between closing and being posted.

A count that is closed and not posted has found variances the ledger has not been told about.
The gap between the two is the window in which the books are knowingly wrong, and a depot that
leaves it open for a fortnight has a fortnight nobody can rely on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class PostLag:
    """One count and how long it waited between closing and posting."""

    session_id: str
    where: str
    closed_on: date
    posted_on: date

    @property
    def days(self) -> int:
        """Days the variances sat unposted."""
        return (self.posted_on - self.closed_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "session": self.session_id,
            "where": self.where,
            "closed_on": self.closed_on.isoformat(),
            "posted_on": self.posted_on.isoformat(),
            "days": self.days,
        }


def count_post_lags(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PostLag, ...]:
    """Counts posted in the period, the longest wait first."""
    rows = connection.execute(
        """
        SELECT c.id, COALESCE(p.name, 'the depot'), c.closed_at, c.posted_at
        FROM count_sessions AS c
        LEFT JOIN parties AS p ON p.id = c.location_party_id
        WHERE c.posted_at IS NOT NULL AND c.closed_at IS NOT NULL
          AND date(c.posted_at) >= :since AND date(c.posted_at) <= :until
        ORDER BY julianday(date(c.posted_at)) - julianday(date(c.closed_at)) DESC, c.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        PostLag(
            session_id=str(row[0]),
            where=str(row[1]),
            closed_on=datetime.fromisoformat(str(row[2])).date(),
            posted_on=datetime.fromisoformat(str(row[3])).date(),
        )
        for row in rows
    )
