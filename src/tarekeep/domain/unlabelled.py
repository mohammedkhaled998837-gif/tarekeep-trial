"""Customers holding stock with no label on them.

Labels are how the desk groups its customers: by trade, by round, by who pays late. A
customer holding stock with no label at all is one that falls out of every grouped report,
so this reads them with what they hold.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Unlabelled:
    """One customer holding stock with no label on the record."""

    party_code: str
    party_name: str
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def unlabelled_holders(connection: sqlite3.Connection) -> tuple[Unlabelled, ...]:
    """Every customer holding stock with no label, the biggest holder first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, SUM(h.quantity_outstanding),
               SUM(h.quantity_outstanding * h.rate_cents)
        FROM deposit_holdings AS h
        JOIN parties AS p ON p.id = h.party_id
        WHERE h.quantity_outstanding > 0
          AND NOT EXISTS (SELECT 1 FROM party_tags AS t WHERE t.party_id = p.id)
        GROUP BY p.id
        ORDER BY SUM(h.quantity_outstanding) DESC, p.code
        """
    ).fetchall()
    return tuple(
        Unlabelled(
            party_code=str(row[0]),
            party_name=str(row[1]),
            quantity=int(row[2]),
            value_cents=int(row[3]),
        )
        for row in rows
    )
