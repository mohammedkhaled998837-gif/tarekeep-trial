"""Customers whose cash on the books is worth more than the stock they hold.

Deposit money and deposit liability are two ledgers that should walk together. When a customer has
paid more than the stock they still hold carries, the depot is sitting on money it owes back, and
nobody notices until the customer asks for it. This reads that excess per customer on a day.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.parties import list_parties
from tarekeep.domain.settlement_queries import positions_as_of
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
    accounts = positions_as_of(connection, on=on)
    out = [
        PartyCredit(
            party_code=party.code,
            party_name=party.name,
            cash_cents=account.held_cents,
            owed_cents=account.liability_cents,
        )
        for party in list_parties(connection, role=PartyRole.CUSTOMER, include_inactive=True)
        if (account := accounts.get(party.id)) and account.difference_cents > 0
    ]
    out.sort(key=lambda item: (-item.excess_cents, item.party_code))
    return tuple(out)
