"""What the issued statements charged, read by container type.

A statement line is one movement on a customer's page. Read across a period they say which
type is carrying the depot's deposit: the type that shows up on every statement at the biggest
value is the one whose price and turnaround matter most. This groups the period's statement
lines by type with the quantity and the money behind them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class TypeLines:
    """One container type across a period's statement lines."""

    type_code: str
    type_name: str
    lines: int
    quantity: int
    value_cents: int
    parties: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "lines": self.lines,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "parties": self.parties,
        }


def statement_lines_by_type(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[TypeLines]:
    """The period's statement lines grouped by type, the biggest value first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name, COUNT(*), COALESCE(SUM(l.quantity), 0),
               COALESCE(SUM(l.value_cents), 0), COUNT(DISTINCT s.party_id)
        FROM statement_lines AS l
        JOIN statements AS s ON s.id = l.statement_id
        JOIN container_types AS t ON t.id = l.type_id
        WHERE s.period_start = :since AND s.period_end = :until
        GROUP BY t.id
        ORDER BY 5 DESC, t.code
        """,
        {"since": to_iso_date(period_start), "until": to_iso_date(period_end)},
    ).fetchall()
    return [
        TypeLines(
            type_code=str(row[0]),
            type_name=str(row[1]),
            lines=int(row[2]),
            quantity=int(row[3]),
            value_cents=int(row[4]),
            parties=int(row[5]),
        )
        for row in rows
    ]
