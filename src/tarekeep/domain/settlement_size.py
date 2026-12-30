"""How large a payment each customer makes.

A customer who pays a hundred pounds in one go and one who pays ten pounds ten times are not
the same account to chase or to thank. This reads the smallest, largest and average receipt per
customer over the whole book.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class SettlementSize:
    """One customer's receipts and how big they were."""

    party_code: str
    party_name: str
    receipts: int
    smallest_cents: int
    largest_cents: int
    total_cents: int

    @property
    def average_cents(self) -> int:
        """The average receipt, rounded down to the penny."""
        return self.total_cents // self.receipts if self.receipts else 0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "receipts": self.receipts,
            "smallest_cents": self.smallest_cents,
            "largest_cents": self.largest_cents,
            "average_cents": self.average_cents,
            "total_cents": self.total_cents,
        }


def settlement_sizes(connection: sqlite3.Connection) -> tuple[SettlementSize, ...]:
    """Every customer with a receipt on the book, the largest average first.

    A receipt is money the customer paid in: a refund is the depot paying out, and a receipt
    that has been corrected is not money the depot kept, so neither belongs in the sizes.
    """
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*), MIN(s.amount_cents), MAX(s.amount_cents),
               SUM(s.amount_cents)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE {live_collected("s")}
        GROUP BY p.id
        """,
        {},
    ).fetchall()
    out = [
        SettlementSize(
            party_code=str(row[0]),
            party_name=str(row[1]),
            receipts=int(row[2]),
            smallest_cents=int(row[3]),
            largest_cents=int(row[4]),
            total_cents=int(row[5]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.average_cents, item.party_code))
    return tuple(out)
