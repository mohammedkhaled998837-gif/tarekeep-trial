"""Periods that were closed and then opened again.

Closing a period is the promise that its figures are final. A reopen breaks that promise,
and the reason matters more than the fact: a late docket is housekeeping, a wrong rate is
a correction the auditor will ask about. This reads every reopen on the book with who
did it, when, and why.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class ReopenedPeriod:
    """One close that was lifted."""

    period_id: str
    period_start: date
    period_end: date
    closed_on: date
    closed_by: str
    reopened_on: date
    reopened_by: str
    reason: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "period": self.period_id,
            "start": self.period_start.isoformat(),
            "end": self.period_end.isoformat(),
            "closed_on": self.closed_on.isoformat(),
            "closed_by": self.closed_by,
            "reopened_on": self.reopened_on.isoformat(),
            "reopened_by": self.reopened_by,
            "reason": self.reason,
        }


def reopened_periods(connection: sqlite3.Connection) -> tuple[ReopenedPeriod, ...]:
    """Every period whose close was lifted, the newest reopen first."""
    rows = connection.execute(
        """
        SELECT c.id, c.period_start, c.period_end, c.closed_at, closer.name,
               c.reopened_at, reopener.name, c.reopen_reason
        FROM closed_periods AS c
        JOIN actors AS closer ON closer.id = c.closed_by
        JOIN actors AS reopener ON reopener.id = c.reopened_by
        WHERE c.reopened_at IS NOT NULL
        ORDER BY c.reopened_at DESC, c.id
        """
    ).fetchall()
    return tuple(
        ReopenedPeriod(
            period_id=str(row[0]),
            period_start=date.fromisoformat(str(row[1])),
            period_end=date.fromisoformat(str(row[2])),
            closed_on=datetime.fromisoformat(str(row[3])).date(),
            closed_by=str(row[4]),
            reopened_on=datetime.fromisoformat(str(row[5])).date(),
            reopened_by=str(row[6]),
            reason=None if row[7] is None else str(row[7]),
        )
        for row in rows
    )
