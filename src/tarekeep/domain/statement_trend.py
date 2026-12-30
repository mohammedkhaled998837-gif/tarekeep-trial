"""What the statements issued each month came to.

A statement is the number the customer keeps, so the sum of them is what the book said it was
owed at each month's end. Read month by month, it shows whether the book is growing because
more stock went out or because the same stock was never paid for.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class StatementMonth:
    """One month's statements and what they closed at."""

    month: str
    statements: int
    closing_cents: int
    parties: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "statements": self.statements,
            "closing_cents": self.closing_cents,
            "parties": self.parties,
        }


def statement_trend(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[StatementMonth, ...]:
    """The statements still standing, grouped by the month they cover, newest first."""
    rows = connection.execute(
        """
        SELECT substr(s.period_end, 1, 7) AS month, COUNT(*),
               COALESCE(SUM(s.closing_value_cents), 0), COUNT(DISTINCT s.party_id)
        FROM statements AS s
        WHERE s.superseded_by IS NULL
          AND s.period_end >= :since AND s.period_end <= :until
        GROUP BY month
        ORDER BY month DESC
        """,
        {"since": since.isoformat(), "until": until.isoformat()},
    ).fetchall()
    return tuple(
        StatementMonth(
            month=str(row[0]),
            statements=int(row[1]),
            closing_cents=int(row[2]),
            parties=int(row[3]),
        )
        for row in rows
    )
