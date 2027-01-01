"""The serials that have been in service longest.

A crate that has been in the pool for nine years has been repaired, repainted and dropped more
than once, and the yard knows it by sight. This reads the serials still in service, oldest
first, so a replacement list starts from the ones already carrying the history.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import SERIAL_STATES


@dataclass(frozen=True)
class InService:
    """One serial still in the pool and how long it has served."""

    serial: str
    type_code: str
    state: str
    acquired_on: date

    def age_days(self, on: date) -> int:
        """How long the serial has been in the pool."""
        return (on - self.acquired_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "serial": self.serial,
            "type": self.type_code,
            "state": self.state,
            "acquired_on": self.acquired_on.isoformat(),
            "days": self.age_days(on),
        }


def container_age(
    connection: sqlite3.Connection, *, on: date, over_days: int | None = None
) -> tuple[InService, ...]:
    """Serials still in service, the oldest first, narrowed by the threshold."""
    rows = connection.execute(
        f"""
        SELECT c.serial, t.code, c.state, c.acquired_on
        FROM ({SERIAL_STATES}) AS c
        JOIN container_types AS t ON t.id = c.type_id
        WHERE c.state != 'scrapped'
        ORDER BY c.acquired_on, c.serial
        """,
        {"as_of": on.isoformat()},
    ).fetchall()
    out = tuple(
        InService(
            serial=str(row[0]),
            type_code=str(row[1]),
            state=str(row[2]),
            acquired_on=date.fromisoformat(str(row[3])),
        )
        for row in rows
    )
    if over_days is None:
        return out
    return tuple(item for item in out if item.age_days(on) >= over_days)
