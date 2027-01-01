"""Actors nobody has heard from.

An account that never signs anything is either a person who left or a role nobody fills, and
both are worth knowing before the auditor asks who posted the counts. This reads every actor
with the last thing they recorded and how long ago it was.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class QuietActor:
    """One actor and the last thing they recorded."""

    actor_name: str
    role: str
    active: bool
    last_on: date | None
    records: int

    def days_since(self, on: date) -> int | None:
        """How long since the actor last recorded anything."""
        if self.last_on is None:
            return None
        return (on - self.last_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "actor": self.actor_name,
            "role": self.role,
            "active": self.active,
            "last_on": None if self.last_on is None else self.last_on.isoformat(),
            "days": self.days_since(on),
            "records": self.records,
        }


def quiet_actors(
    connection: sqlite3.Connection, *, over_days: int | None, on: date
) -> tuple[QuietActor, ...]:
    """Every actor, the one silent longest first, narrowed by the threshold."""
    rows = connection.execute(
        """
        SELECT a.name, a.role, a.active,
               (SELECT MAX(e.at) FROM audit_events AS e
                WHERE e.actor_id = a.id AND date(e.at) <= :on),
               (SELECT COUNT(*) FROM audit_events AS e
                WHERE e.actor_id = a.id AND date(e.at) <= :on)
        FROM actors AS a
        ORDER BY a.name
        """,
        {"on": on.isoformat()},
    ).fetchall()
    out = [
        QuietActor(
            actor_name=str(row[0]),
            role=str(row[1]),
            active=bool(row[2]),
            last_on=None if row[3] is None else datetime.fromisoformat(str(row[3])).date(),
            records=int(row[4]),
        )
        for row in rows
    ]
    if over_days is not None:
        out = [
            item
            for item in out
            if item.days_since(on) is None or (item.days_since(on) or 0) >= over_days
        ]
    out.sort(
        key=lambda item: (
            item.last_on is not None,
            item.last_on or date.min,
            item.actor_name,
        )
    )
    return tuple(out)
