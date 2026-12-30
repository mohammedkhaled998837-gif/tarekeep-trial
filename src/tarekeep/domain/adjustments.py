"""Stock the ledger moved without a container changing hands.

An adjustment is the operator saying the count of a pooled type is wrong and writing the
difference down. Each one is a small admission, so the useful report is not the total but
the list: what was moved, by how much, who signed it and what they said it was for.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Adjustment:
    """One adjustment written against a pooled type."""

    movement_id: str
    type_code: str
    on: date
    delta: int
    actor_name: str
    note: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "movement": self.movement_id,
            "type": self.type_code,
            "on": self.on.isoformat(),
            "delta": self.delta,
            "actor": self.actor_name,
            "note": self.note,
        }


@dataclass(frozen=True)
class AdjustmentReading:
    """The period's adjustments and what they came to."""

    since: date
    until: date
    adjustments: tuple[Adjustment, ...]

    @property
    def delta(self) -> int:
        """What the adjustments added to the book, or took away."""
        return sum(item.delta for item in self.adjustments)

    def payload(self) -> dict[str, object]:
        """The whole reading as the JSON surface shows it."""
        return {
            "since": self.since.isoformat(),
            "until": self.until.isoformat(),
            "count": len(self.adjustments),
            "delta": self.delta,
            "adjustments": [item.payload() for item in self.adjustments],
        }


def adjustments(connection: sqlite3.Connection, *, since: date, until: date) -> AdjustmentReading:
    """Every adjustment recorded in the period, the biggest move first."""
    rows = connection.execute(
        """
        SELECT m.id, t.code, m.occurred_on, m.adjust_delta, a.name, m.note
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        JOIN actors AS a ON a.id = m.actor_id
        WHERE m.kind = 'adjust'
          AND m.adjust_delta IS NOT NULL
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        ORDER BY ABS(m.adjust_delta) DESC, m.occurred_on, m.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return AdjustmentReading(
        since=since,
        until=until,
        adjustments=tuple(
            Adjustment(
                movement_id=str(row[0]),
                type_code=str(row[1]),
                on=date.fromisoformat(str(row[2])),
                delta=int(row[3]),
                actor_name=str(row[4]),
                note=None if row[5] is None else str(row[5]),
            )
            for row in rows
        ),
    )
