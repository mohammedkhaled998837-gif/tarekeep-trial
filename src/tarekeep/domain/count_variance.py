"""What the counts found, container type by container type.

A count session tells the auditor one number: the variance it booked. That number is
only useful once it is read per type, because a depot can be three crates short and four
trays long and still show a single net figure that looks like nothing happened. This
gathers the posted sessions over a period and adds up what each type came up short by.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class TypeVariance:
    """One container type's showing across the period's posted counts."""

    type_code: str
    type_name: str
    sessions: int
    expected: int
    counted: int

    @property
    def variance(self) -> int:
        """What the counts found against what the ledger expected."""
        return self.counted - self.expected

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "sessions": self.sessions,
            "expected": self.expected,
            "counted": self.counted,
            "variance": self.variance,
        }


def variance_by_type(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeVariance, ...]:
    """Every type counted in the period, the biggest shortfall first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               COUNT(DISTINCT c.id),
               COALESCE(SUM(l.expected_quantity), 0),
               COALESCE(SUM(l.counted_quantity), 0)
        FROM count_sessions AS c
        JOIN count_lines AS l ON l.session_id = c.id
        JOIN container_types AS t ON t.id = l.type_id
        WHERE c.posted_at IS NOT NULL
          AND date(c.posted_at) >= :since AND date(c.posted_at) <= :until
        GROUP BY t.id
        ORDER BY (COALESCE(SUM(l.counted_quantity), 0)
                  - COALESCE(SUM(l.expected_quantity), 0)), t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        TypeVariance(
            type_code=str(row[0]),
            type_name=str(row[1]),
            sessions=int(row[2]),
            expected=int(row[3]),
            counted=int(row[4]),
        )
        for row in rows
    )
