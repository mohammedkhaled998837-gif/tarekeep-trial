"""How long after a period ends its statement is issued.

The customer's statement is only worth arguing with once it exists. A period that closed six
weeks ago and still has no statement is a conversation the desk has not started, so this reads
the gap between the period end and the day the statement was generated.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class StatementLag:
    """One statement and how long after its period it was issued."""

    statement_id: str
    party_code: str
    period_end: date
    issued_on: date

    @property
    def days(self) -> int:
        """How long the customer waited after the period ended."""
        return (self.issued_on - self.period_end).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "period_end": self.period_end.isoformat(),
            "issued_on": self.issued_on.isoformat(),
            "days": self.days,
        }


def statement_lag(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[StatementLag, ...]:
    """Statements issued in the period, the longest wait first."""
    rows = connection.execute(
        """
        SELECT s.id, p.code, s.period_end, s.generated_at
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE date(s.generated_at) >= :since AND date(s.generated_at) <= :until
        ORDER BY julianday(date(s.generated_at)) - julianday(s.period_end) DESC, s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        StatementLag(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            period_end=date.fromisoformat(str(row[2])),
            issued_on=datetime.fromisoformat(str(row[3])).date(),
        )
        for row in rows
    )
