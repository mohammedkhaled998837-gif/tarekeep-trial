"""How much of the book each customer is.

Concentration is the quiet risk in a deposit ledger: if four customers carry half the deposit,
one of them leaving is a month nobody planned for. This reads each customer's share of what is
owed and of what is out, so the shape of the book is visible rather than felt.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

PERCENT = 100.0


@dataclass(frozen=True)
class Share:
    """One customer's part of the book."""

    party_code: str
    party_name: str
    value_cents: int
    quantity: int

    def share(self, total_cents: int) -> float:
        """The part of the whole book's value this customer carries."""
        return self.value_cents * PERCENT / total_cents if total_cents else 0.0

    def payload(self, total_cents: int) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "value_cents": self.value_cents,
            "quantity": self.quantity,
            "share": round(self.share(total_cents), 1),
        }


def party_shares(connection: sqlite3.Connection) -> tuple[tuple[Share, ...], int]:
    """Every customer holding stock, the biggest share first, and the book's total."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, SUM(h.quantity_outstanding * h.rate_cents),
               SUM(h.quantity_outstanding)
        FROM deposit_holdings AS h
        JOIN parties AS p ON p.id = h.party_id
        WHERE h.quantity_outstanding > 0
        GROUP BY p.id
        ORDER BY SUM(h.quantity_outstanding * h.rate_cents) DESC, p.code
        """
    ).fetchall()
    shares = tuple(
        Share(
            party_code=str(row[0]),
            party_name=str(row[1]),
            value_cents=int(row[2]),
            quantity=int(row[3]),
        )
        for row in rows
    )
    return shares, sum(item.value_cents for item in shares)
