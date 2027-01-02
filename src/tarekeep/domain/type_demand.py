"""What each type was asked for, month by month.

The stock report says what stands on the shelf; this says what customers were taking and when.
A type whose demand halves over three months is a type to stop buying, and the monthly line is
the only place that shows before the year end does.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import ISSUE_ENTRIES


@dataclass(frozen=True)
class DemandPoint:
    """One type in one month."""

    month: str
    type_code: str
    issues: int
    quantity: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "type": self.type_code,
            "issues": self.issues,
            "quantity": self.quantity,
        }


def type_demand(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DemandPoint, ...]:
    """Issues per type per month, the newest month first."""
    rows = connection.execute(
        f"""
        SELECT substr(m.occurred_on, 1, 7) AS month, t.code, SUM(m.issues),
               COALESCE(SUM(m.quantity), 0)
        FROM ({ISSUE_ENTRIES}) AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY month, t.id
        HAVING SUM(m.issues) != 0 OR SUM(m.quantity) != 0
        ORDER BY month DESC, t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        DemandPoint(
            month=str(row[0]),
            type_code=str(row[1]),
            issues=int(row[2]),
            quantity=int(row[3]),
        )
        for row in rows
    )
