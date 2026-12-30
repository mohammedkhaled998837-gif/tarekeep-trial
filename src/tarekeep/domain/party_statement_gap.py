"""Customers whose stock moved in a period and never got a statement for it.

The empty statements report catches a page with nothing on it; this is the other hole. A customer
whose containers went out and came back inside a period, with no statement covering those days,
has movements the ledger recorded and the customer was never told about, which is the argument
that arrives a quarter later with a shoebox of delivery notes.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class StatementGap:
    """One customer with movements in the period and no statement over them."""

    party_code: str
    party_name: str
    movements: int
    quantity: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "movements": self.movements,
            "quantity": self.quantity,
        }


def statement_gaps(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[StatementGap, ...]:
    """Customers whose movements were never covered, the busiest first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(*), SUM(m.quantity)
        FROM movements AS m
        JOIN parties AS p ON p.id = COALESCE(m.to_party_id, m.from_party_id)
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
          AND NOT EXISTS (
              SELECT 1 FROM statements AS s
              WHERE s.party_id = p.id
                AND s.period_start <= :until AND s.period_end >= :since
          )
        GROUP BY p.id
        ORDER BY SUM(m.quantity) DESC, p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        StatementGap(
            party_code=str(row[0]),
            party_name=str(row[1]),
            movements=int(row[2]),
            quantity=int(row[3]),
        )
        for row in rows
    )
