"""Statements issued that nobody can prove were handed over.

A generated statement is a claim the depot made in writing; without a handover recorded it is a
claim the customer may never have read. This reads the statements issued in a period that have no
delivery against them, oldest first, with how long they have been sitting, so the ones that went
out by nobody's hand are the ones somebody is asked about.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Undelivered:
    """One statement issued with no delivery recorded against it."""

    statement_id: str
    party_code: str
    party_name: str
    issued_on: date
    closing_cents: int
    waiting_days: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "issued_on": self.issued_on.isoformat(),
            "closing_cents": self.closing_cents,
            "waiting_days": self.waiting_days,
        }


def undelivered_statements(
    connection: sqlite3.Connection, *, since: date, until: date, today: date
) -> tuple[Undelivered, ...]:
    """Statements issued in the period with no delivery, the oldest first."""
    rows = connection.execute(
        """
        SELECT s.id, p.code, p.name, s.generated_at, s.closing_value_cents
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        LEFT JOIN statement_deliveries AS d ON d.statement_id = s.id
        WHERE d.id IS NULL AND s.status = 'issued'
          AND date(s.generated_at) >= :since AND date(s.generated_at) <= :until
        ORDER BY date(s.generated_at), s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        Undelivered(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            issued_on=datetime.fromisoformat(str(row[3])).date(),
            closing_cents=int(row[4]),
            waiting_days=(today - datetime.fromisoformat(str(row[3])).date()).days,
        )
        for row in rows
    )
