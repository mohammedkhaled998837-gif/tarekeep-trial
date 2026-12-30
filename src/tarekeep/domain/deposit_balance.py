"""What each customer has paid in and taken back out over the whole book.

The cash a customer has with the depot is the money they handed over less the money handed
back, and reading it per customer is how a refund conversation starts. This is the lifetime
figure, not the period's, so it answers "what do we hold of theirs" rather than "what moved".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class CashBalance:
    """One customer's collected and refunded deposit."""

    party_code: str
    party_name: str
    collected_cents: int
    refunded_cents: int

    @property
    def held_cents(self) -> int:
        """What the depot still holds of the customer's money."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "held_cents": self.held_cents,
        }


def deposit_balances(connection: sqlite3.Connection) -> tuple[CashBalance, ...]:
    """Every customer with deposit money on the book, the largest balance first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name,
               COALESCE(SUM(CASE WHEN s.kind = 'collected' THEN s.amount_cents ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN s.kind = 'refunded' THEN s.amount_cents ELSE 0 END), 0)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        GROUP BY p.id
        """
    ).fetchall()
    out = [
        CashBalance(
            party_code=str(row[0]),
            party_name=str(row[1]),
            collected_cents=int(row[2]),
            refunded_cents=int(row[3]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.held_cents, item.party_code))
    return tuple(out)
