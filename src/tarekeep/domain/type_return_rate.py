"""How much of each type comes back after it goes out.

Damage is measured per type already; returns are not, and they are the other half of the same
question. A type that goes out a thousand times and comes back eight hundred is either being kept
or being lost, and either way the pool pays for it, so this reads the returns against the issues per
type for a period.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

HUNDRED = 100


@dataclass(frozen=True)
class TypeReturnRate:
    """One type's returns measured against what went out."""

    type_code: str
    type_name: str
    issued: int
    returned: int

    @property
    def rate(self) -> float:
        """Containers back for every hundred issued."""
        return self.returned * HUNDRED / self.issued if self.issued else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "issued": self.issued,
            "returned": self.returned,
            "rate": round(self.rate, 1),
        }


def type_return_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeReturnRate, ...]:
    """Every type issued in the period, the weakest return rate first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'return' THEN m.quantity ELSE 0 END), 0)
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.kind IN ('issue', 'return')
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY t.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        TypeReturnRate(
            type_code=str(row[0]),
            type_name=str(row[1]),
            issued=int(row[2]),
            returned=int(row[3]),
        )
        for row in rows
        if int(row[2]) > 0
    ]
    out.sort(key=lambda item: (item.rate, -item.issued, item.type_code))
    return tuple(out)
