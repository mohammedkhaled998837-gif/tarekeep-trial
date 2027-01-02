"""Statements that were replaced by a correction.

When a statement is wrong the desk does not edit it: it issues a corrected one and marks
the old one replaced. The pair is the record of what changed, and the difference in what
the customer was told is the number that matters if the change is ever questioned.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class SupersededStatement:
    """One statement that a later one replaced."""

    statement_id: str
    replacement_id: str
    party_code: str
    party_name: str
    period_start: date
    period_end: date
    was_cents: int
    now_cents: int

    @property
    def difference_cents(self) -> int:
        """What the correction moved the customer's closing figure by."""
        return self.now_cents - self.was_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "replacement": self.replacement_id,
            "party": self.party_code,
            "name": self.party_name,
            "start": self.period_start.isoformat(),
            "end": self.period_end.isoformat(),
            "was_cents": self.was_cents,
            "now_cents": self.now_cents,
            "difference_cents": self.difference_cents,
        }


def superseded_statements(connection: sqlite3.Connection) -> tuple[SupersededStatement, ...]:
    """Every replaced statement with the figure it carried before and after.

    One page can replace both pages of a merged customer. Its figure stands against the
    first of them and the other one is left with nothing, so the change adds up once.
    """
    rows = connection.execute(
        """
        SELECT old.id, new.id, p.code, p.name, old.period_start, old.period_end,
               old.closing_value_cents,
               CASE WHEN EXISTS (
                   SELECT 1 FROM statements AS other
                   WHERE other.superseded_by = old.superseded_by AND other.id < old.id
               ) THEN 0 ELSE new.closing_value_cents END
        FROM statements AS old
        JOIN statements AS new ON new.id = old.superseded_by
        JOIN parties AS p ON p.id = old.party_id
        ORDER BY old.period_start DESC, p.code, old.id
        """
    ).fetchall()
    return tuple(
        SupersededStatement(
            statement_id=str(row[0]),
            replacement_id=str(row[1]),
            party_code=str(row[2]),
            party_name=str(row[3]),
            period_start=date.fromisoformat(str(row[4])),
            period_end=date.fromisoformat(str(row[5])),
            was_cents=int(row[6]),
            now_cents=int(row[7]),
        )
        for row in rows
    )
