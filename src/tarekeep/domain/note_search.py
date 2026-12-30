"""Movements whose note mentions something.

The note is where the yard writes down what the ledger cannot: a dented crate, a driver who
was rude, a customer who promised to pay on Friday. Reading them by word is how that record
becomes usable instead of a column nobody scrolls.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Note:
    """One movement whose note matched."""

    movement_id: str
    on: date
    kind: str
    type_code: str
    quantity: int
    note: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "movement": self.movement_id,
            "on": self.on.isoformat(),
            "kind": self.kind,
            "type": self.type_code,
            "quantity": self.quantity,
            "note": self.note,
        }


def notes_matching(
    connection: sqlite3.Connection, *, match: str, since: date, until: date
) -> tuple[Note, ...]:
    """Every movement in the period whose note holds the word, the newest first."""
    rows = connection.execute(
        """
        SELECT m.id, m.occurred_on, m.kind, t.code, m.quantity, m.note
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.note IS NOT NULL
          AND m.note LIKE :pattern
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        ORDER BY m.occurred_on DESC, m.id DESC
        """,
        {
            "pattern": f"%{match}%",
            "since": to_iso_date(since),
            "until": to_iso_date(until),
        },
    ).fetchall()
    return tuple(
        Note(
            movement_id=str(row[0]),
            on=date.fromisoformat(str(row[1])),
            kind=str(row[2]),
            type_code=str(row[3]),
            quantity=int(row[4]),
            note=str(row[5]),
        )
        for row in rows
    )
