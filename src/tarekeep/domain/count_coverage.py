"""Which container types have not been counted lately.

A count is only evidence while it is recent: a type counted in March says nothing about
August. This reads, per type, the last posted count and how long ago it was, so a depot
can see which shelves the auditor has actually looked at this quarter.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.store.sql import active_on


@dataclass(frozen=True)
class CountCoverage:
    """One container type and when it was last counted."""

    type_code: str
    type_name: str
    counted: int
    last_counted_on: date | None

    def days_since(self, on: date) -> int | None:
        """How long since the last posted count, or nothing when never counted."""
        if self.last_counted_on is None:
            return None
        return (on - self.last_counted_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "counts": self.counted,
            "last_counted_on": None
            if self.last_counted_on is None
            else self.last_counted_on.isoformat(),
            "days": self.days_since(on),
        }


def count_coverage(connection: sqlite3.Connection, *, on: date) -> tuple[CountCoverage, ...]:
    """Every type in use on the day with its last posted count by the day, the stalest first.

    A count posted in December had not been posted in November, so a page drawn for November
    that counted it would call a type covered that nobody had counted yet.
    """
    rows = connection.execute(
        f"""
        SELECT t.code, t.name,
               COUNT(DISTINCT c.id),
               MAX(c.posted_at)
        FROM container_types AS t
        LEFT JOIN count_lines AS l ON l.type_id = t.id
        LEFT JOIN count_sessions AS c ON c.id = l.session_id AND c.posted_at IS NOT NULL
                                    AND substr(c.posted_at, 1, 10) <= :on
        WHERE {active_on("t")}
        GROUP BY t.id
        ORDER BY t.code
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    out = [
        CountCoverage(
            type_code=str(row[0]),
            type_name=str(row[1]),
            counted=int(row[2]),
            last_counted_on=None if row[3] is None else date.fromisoformat(str(row[3])[:10]),
        )
        for row in rows
    ]
    out.sort(
        key=lambda item: (
            item.last_counted_on is not None,
            item.last_counted_on or date.min,
            item.type_code,
        )
    )
    return tuple(out)
