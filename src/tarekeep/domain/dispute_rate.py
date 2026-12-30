"""How often a customer argues with their statement.

A dispute is not a mistake on its own; the rate is. A customer who disputes one statement in
twenty is checking the figures, and one who disputes half of them is either being overcharged
or looking for a discount. This reads the disputes against the statements issued.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

PERCENT = 100.0


@dataclass(frozen=True)
class DisputeRate:
    """One customer's statements and how many were argued with."""

    party_code: str
    party_name: str
    statements: int
    disputed: int

    @property
    def percent(self) -> float:
        """The part of the statements that were disputed."""
        return self.disputed * PERCENT / self.statements if self.statements else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "statements": self.statements,
            "disputed": self.disputed,
            "percent": round(self.percent, 1),
        }


def dispute_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DisputeRate, ...]:
    """Every customer whose statements were issued in the period, the highest rate first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(DISTINCT s.id),
               COUNT(DISTINCT d.statement_id)
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        LEFT JOIN statement_disputes AS d ON d.statement_id = s.id
        WHERE date(s.generated_at) >= :since AND date(s.generated_at) <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        DisputeRate(
            party_code=str(row[0]),
            party_name=str(row[1]),
            statements=int(row[2]),
            disputed=int(row[3]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.percent, item.party_code))
    return tuple(out)
