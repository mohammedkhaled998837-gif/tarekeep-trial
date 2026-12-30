"""What kinds of change the period was made of.

The audit trail records every action under a name, and the mix of those names says what the
month was: mostly issues and returns is trading, mostly settings and reopens is housekeeping.
This counts the period's actions by name, the busiest first.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class ActionCount:
    """One kind of change and how often it was recorded."""

    action: str
    changes: int
    actors: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"action": self.action, "changes": self.changes, "actors": self.actors}


def audit_kind_mix(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ActionCount, ...]:
    """Every action recorded in the period, the most frequent first."""
    rows = connection.execute(
        """
        SELECT e.action, COUNT(*), COUNT(DISTINCT e.actor_id)
        FROM audit_events AS e
        WHERE date(e.at) >= :since AND date(e.at) <= :until
        GROUP BY e.action
        ORDER BY COUNT(*) DESC, e.action
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        ActionCount(action=str(row[0]), changes=int(row[1]), actors=int(row[2])) for row in rows
    )
