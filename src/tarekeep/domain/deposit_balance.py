"""What each customer has paid in and taken back out over the whole book.

The cash a customer has with the depot is the money they handed over less the money handed
back, and reading it per customer is how a refund conversation starts. This is the lifetime
figure, not the period's, so it answers "what do we hold of theirs" rather than "what moved".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.domain.settlement_queries import CASH_BALANCES


@dataclass(frozen=True)
class CashBalance:
    """One customer's collected and refunded deposit."""

    party_code: str
    party_name: str
    collected_cents: int
    refunded_cents: int
    forfeited_cents: int

    @property
    def held_cents(self) -> int:
        """What the depot still holds of the customer's money."""
        return self.collected_cents - self.refunded_cents - self.forfeited_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "forfeited_cents": self.forfeited_cents,
            "held_cents": self.held_cents,
        }


def deposit_balances(connection: sqlite3.Connection) -> tuple[CashBalance, ...]:
    """Every customer with deposit money on the book, the largest balance first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, s.collected, s.refunded, s.forfeited
        FROM ({CASH_BALANCES}) AS s
        JOIN parties AS p ON p.id = s.party_id
        """,
        {"on": None},
    ).fetchall()
    out = [
        CashBalance(
            party_code=str(row[0]),
            party_name=str(row[1]),
            collected_cents=int(row[2]),
            refunded_cents=int(row[3]),
            forfeited_cents=int(row[4]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.held_cents, item.party_code))
    return tuple(out)
