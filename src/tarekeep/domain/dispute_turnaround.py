"""How long a customer waits for an answer on a statement.

The dispute queue says who is waiting; this says how long they waited. A customer who
argues a statement and hears back in two days is a customer who keeps arguing; one who
hears back in six weeks has already told the story to somebody else.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Turnaround:
    """One customer's decided disputes and how long the answers took."""

    party_code: str
    party_name: str
    decided: int
    total_days: int

    @property
    def average_days(self) -> float:
        """The average wait before the desk answered."""
        return self.total_days / self.decided if self.decided else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "decided": self.decided,
            "average_days": round(self.average_days, 1),
        }


def dispute_turnaround(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[Turnaround, ...]:
    """Every customer whose dispute was decided in the period, the slowest first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(*),
               SUM(julianday(date(d.resolved_at)) - julianday(d.raised_on))
        FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        JOIN parties AS p ON p.id = s.party_id
        WHERE d.status IN ('upheld', 'rejected')
          AND date(d.resolved_at) >= :since AND date(d.resolved_at) <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        Turnaround(
            party_code=str(row[0]),
            party_name=str(row[1]),
            decided=int(row[2]),
            total_days=int(row[3] or 0),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.average_days, item.party_code))
    return tuple(out)
