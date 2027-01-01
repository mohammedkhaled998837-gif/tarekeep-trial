"""Counts that were opened and never posted.

A stock count is a promise to the auditor that the ledger agrees with the shelves. While
a session sits unposted the variances it found are not on the books, and a session left
open for weeks is the same as no count at all. This lists the ones still waiting, oldest
first, with what they found.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

DEPOT = "the depot"


@dataclass(frozen=True)
class UnpostedCount:
    """One count session that has not reached the ledger."""

    session_id: str
    where: str
    status: str
    opened_on: date
    opened_by: str
    lines: int
    expected: int
    counted: int

    def age_days(self, on: date) -> int:
        """How long the session has been waiting to be posted."""
        return (on - self.opened_on).days

    @property
    def variance(self) -> int:
        """What the counter found against what the ledger expected."""
        return self.counted - self.expected

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "session": self.session_id,
            "where": self.where,
            "status": self.status,
            "opened_on": self.opened_on.isoformat(),
            "opened_by": self.opened_by,
            "lines": self.lines,
            "expected": self.expected,
            "counted": self.counted,
            "variance": self.variance,
            "days": self.age_days(on),
        }


def unposted_counts(
    connection: sqlite3.Connection, *, on: date = date.max
) -> tuple[UnpostedCount, ...]:
    """Every count session the ledger is still waiting on, oldest first."""
    rows = connection.execute(
        """
        SELECT c.id, COALESCE(p.name, :depot),
               CASE WHEN substr(c.closed_at,1,10)<=:day THEN 'closed' ELSE 'open' END,
               c.opened_at, a.name,
               COUNT(l.position),
               COALESCE(SUM(l.expected_quantity), 0),
               COALESCE(SUM(CASE WHEN substr(c.closed_at,1,10)<=:day THEN l.counted_quantity
                    ELSE (SELECT h.quantity FROM count_readings h
                          WHERE h.session_id=c.id AND h.type_id=l.type_id AND h.recorded_on<=:day
                          ORDER BY h.recorded_on DESC LIMIT 1) END),0)
        FROM count_sessions AS c
        LEFT JOIN parties AS p ON p.id = c.location_party_id
        JOIN actors AS a ON a.id = c.opened_by
        LEFT JOIN count_lines AS l ON l.session_id = c.id
        WHERE substr(c.opened_at,1,10)<=:day
          AND (c.posted_at IS NULL OR substr(c.posted_at,1,10)>:day)
          AND NOT EXISTS (SELECT 1 FROM audit_events e WHERE e.action='count.cancel'
                          AND e.entity_id=c.id AND substr(e.at,1,10)<=:day)
        GROUP BY c.id
        ORDER BY c.opened_at, c.id
        """,
        {"depot": DEPOT, "day": on.isoformat()},
    ).fetchall()
    return tuple(
        UnpostedCount(
            session_id=str(row[0]),
            where=str(row[1]),
            status=str(row[2]),
            opened_on=datetime.fromisoformat(str(row[3])).date(),
            opened_by=str(row[4]),
            lines=int(row[5]),
            expected=int(row[6]),
            counted=int(row[7]),
        )
        for row in rows
    )
