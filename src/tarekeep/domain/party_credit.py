"""Customers whose cash on the books is worth more than the stock they hold.

Deposit money and deposit liability are two ledgers that should walk together. When a customer has
paid more than the stock they still hold carries, the depot is sitting on money it owes back, and
nobody notices until the customer asks for it. This reads that excess per customer on a day.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.spec.enums import PartyRole


@dataclass(frozen=True)
class PartyCredit:
    """One customer holding more cash with the depot than stock."""

    party_code: str
    party_name: str
    cash_cents: int
    owed_cents: int

    @property
    def excess_cents(self) -> int:
        """The money the depot holds beyond what the stock carries."""
        return self.cash_cents - self.owed_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "cash_cents": self.cash_cents,
            "owed_cents": self.owed_cents,
            "excess_cents": self.excess_cents,
        }


def party_credits(connection: sqlite3.Connection, *, on: date) -> tuple[PartyCredit, ...]:
    """Customers in credit on a day, the largest excess first.

    Both sides read the day: the cash is the settlements up to it, and the stock is the lots
    with what was still out of them then, not the position recorded now. A customer who
    returned the last crate in December still owed the deposit in November.
    """
    rows = connection.execute(
        """
        SELECT p.id, p.code, p.name,
               COALESCE((
                   SELECT SUM(CASE WHEN s.kind = 'collected'
                                   THEN s.amount_cents ELSE -s.amount_cents END)
                   FROM settlements AS s
                   WHERE s.party_id = p.id AND s.occurred_on <= :on
               ), 0) AS cash
        FROM parties AS p
        WHERE p.role = :customer
        """,
        {"on": to_iso_date(on), "customer": PartyRole.CUSTOMER.value},
    ).fetchall()
    owed: dict[str, int] = {}
    for holding in outstanding_as_of(connection, on=on):
        owed[holding.party_id] = (
            owed.get(holding.party_id, 0) + holding.rate_cents * holding.quantity_outstanding
        )
    out = [
        PartyCredit(
            party_code=str(row[1]),
            party_name=str(row[2]),
            cash_cents=int(row[3]),
            owed_cents=owed.get(str(row[0]), 0),
        )
        for row in rows
        if int(row[3]) > owed.get(str(row[0]), 0)
    ]
    out.sort(key=lambda item: (-item.excess_cents, item.party_code))
    return tuple(out)
