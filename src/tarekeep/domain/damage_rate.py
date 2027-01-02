"""How much damage a type takes for every hundred sent out.

A count of damaged crates says nothing on its own: forty is fine if four thousand went out
and terrible if eighty did. This reads the damage against the issues of the same period, so
the types can be compared with each other rather than with the depot's mood.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import ISSUE_ENTRIES
from tarekeep.domain.movement_records import live_movement

HUNDRED = 100


@dataclass(frozen=True)
class DamageRate:
    """One type's damage measured against what it sent out."""

    type_code: str
    type_name: str
    issued: int
    damaged: int

    @property
    def per_hundred(self) -> float:
        """Damaged containers for every hundred issued."""
        return self.damaged * HUNDRED / self.issued if self.issued else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "issued": self.issued,
            "damaged": self.damaged,
            "per_hundred": round(self.per_hundred, 2),
        }


def damage_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DamageRate, ...]:
    """Every type issued in the period, the worst damage rate first."""
    rows = connection.execute(
        f"""
        SELECT t.code, t.name,
               COALESCE(SUM(m.issued), 0), COALESCE(SUM(m.damaged), 0)
        FROM (
            SELECT type_id, occurred_on, quantity AS issued, 0 AS damaged FROM ({ISSUE_ENTRIES})
            UNION ALL
            SELECT d.type_id, d.occurred_on, 0, d.quantity FROM movements AS d
            WHERE d.kind = 'damage' AND {live_movement("d", ":until")}
        ) AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY t.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        DamageRate(
            type_code=str(row[0]),
            type_name=str(row[1]),
            issued=int(row[2]),
            damaged=int(row[3]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.per_hundred, item.type_code))
    return tuple(out)
