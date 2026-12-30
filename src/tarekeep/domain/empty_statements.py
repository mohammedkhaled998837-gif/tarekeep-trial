"""Statements issued with nothing on them.

A statement with no movement in its period is a page the customer opens and finds empty. It
is not wrong, but a run that produces a stack of them is a run that should have skipped
those accounts, and the desk should see the names rather than find out from a phone call.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class EmptyStatement:
    """One statement issued for a period the customer did nothing in."""

    statement_id: str
    party_code: str
    party_name: str
    period_start: date
    period_end: date
    status: str
    delivered: bool

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "start": self.period_start.isoformat(),
            "end": self.period_end.isoformat(),
            "status": self.status,
            "delivered": self.delivered,
        }


def empty_statements(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[EmptyStatement, ...]:
    """Every statement issued in the period with no line on it, the newest first."""
    rows = connection.execute(
        """
        SELECT s.id, p.code, p.name, s.period_start, s.period_end, s.status,
               EXISTS (SELECT 1 FROM statement_deliveries AS d WHERE d.statement_id = s.id)
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE date(s.generated_at) >= :since AND date(s.generated_at) <= :until
          AND NOT EXISTS (SELECT 1 FROM statement_lines AS l WHERE l.statement_id = s.id)
        ORDER BY s.period_start DESC, p.code, s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        EmptyStatement(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            period_start=date.fromisoformat(str(row[3])),
            period_end=date.fromisoformat(str(row[4])),
            status=str(row[5]),
            delivered=bool(row[6]),
        )
        for row in rows
    )
