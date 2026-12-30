"""Entries written down days after the day they happened.

A movement carries two dates: the day it happened and the day it was written. When the second
is well behind the first the books were wrong for that stretch, and a month that was closed on
the strength of them was closed on a guess. This reads the gap per movement.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class LateEntry:
    """One movement written after the day it happened."""

    movement_id: str
    kind: str
    type_code: str
    occurred_on: date
    recorded_on: date
    actor_name: str

    @property
    def days(self) -> int:
        """How many days passed before the entry was written."""
        return (self.recorded_on - self.occurred_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "movement": self.movement_id,
            "kind": self.kind,
            "type": self.type_code,
            "occurred_on": self.occurred_on.isoformat(),
            "recorded_on": self.recorded_on.isoformat(),
            "days": self.days,
            "actor": self.actor_name,
        }


def movement_lag(
    connection: sqlite3.Connection, *, since: date, until: date, minimum: int = 1
) -> tuple[LateEntry, ...]:
    """Movements written at least the given days late, the latest entry first."""
    rows = connection.execute(
        """
        SELECT m.id, m.kind, t.code, m.occurred_on, m.recorded_at, a.name
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        JOIN actors AS a ON a.id = m.actor_id
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
          AND CAST(julianday(date(m.recorded_at)) - julianday(m.occurred_on) AS INTEGER) >= :min
        ORDER BY CAST(julianday(date(m.recorded_at)) - julianday(m.occurred_on) AS INTEGER) DESC,
                 m.id DESC
        """,
        {
            "since": to_iso_date(since),
            "until": to_iso_date(until),
            "min": minimum,
        },
    ).fetchall()
    return tuple(
        LateEntry(
            movement_id=str(row[0]),
            kind=str(row[1]),
            type_code=str(row[2]),
            occurred_on=date.fromisoformat(str(row[3])),
            recorded_on=datetime.fromisoformat(str(row[4])).date(),
            actor_name=str(row[5]),
        )
        for row in rows
    )
