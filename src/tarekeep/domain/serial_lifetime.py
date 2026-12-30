"""How long the serial-tracked stock lasts.

A pooled crate is a number; a serial-tracked one has a life: it comes in, it goes out, and
one day it is retired. Reading the retired serials by type says how long the stock actually
serves before it is written off, which is the number a purchase decision rests on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class TypeLifetime:
    """One type's retired serials and how long they served."""

    type_code: str
    type_name: str
    retired: int
    total_days: int

    @property
    def average_days(self) -> float:
        """The average life of the type's retired serials."""
        return self.total_days / self.retired if self.retired else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "retired": self.retired,
            "average_days": round(self.average_days, 1),
        }


def serial_lifetime(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeLifetime, ...]:
    """Every type whose serials were retired in the period, the shortest life first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name, COUNT(*),
               SUM(julianday(c.retired_on) - julianday(c.acquired_on))
        FROM containers AS c
        JOIN container_types AS t ON t.id = c.type_id
        WHERE c.retired_on IS NOT NULL
          AND c.retired_on >= :since AND c.retired_on <= :until
        GROUP BY t.id
        """,
        {"since": since.isoformat(), "until": until.isoformat()},
    ).fetchall()
    out = [
        TypeLifetime(
            type_code=str(row[0]),
            type_name=str(row[1]),
            retired=int(row[2]),
            total_days=int(row[3] or 0),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (item.average_days, item.type_code))
    return tuple(out)
