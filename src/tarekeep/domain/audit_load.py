"""How much the book changed each day.

The audit trail is the record nobody reads until something goes wrong, and then the question
is always the same: what happened on that day. This reads the period day by day with how many
changes were signed, by how many people, across how many kinds of change.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class DayAudit:
    """One day of recorded changes."""

    on: date
    changes: int
    actors: int
    kinds: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "on": self.on.isoformat(),
            "changes": self.changes,
            "actors": self.actors,
            "kinds": self.kinds,
        }


def audit_load(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[DayAudit, ...]:
    """Every day in the stretch with changes on it, the busiest first."""
    rows = connection.execute(
        """
        SELECT date(e.at) AS day, COUNT(*),
               COUNT(DISTINCT e.actor_id), COUNT(DISTINCT e.action)
        FROM audit_events AS e
        WHERE date(e.at) >= :since AND date(e.at) <= :until
        GROUP BY day
        ORDER BY COUNT(*) DESC, day
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        DayAudit(
            on=date.fromisoformat(str(row[0])),
            changes=int(row[1]),
            actors=int(row[2]),
            kinds=int(row[3]),
        )
        for row in rows
    )
