"""Customers who opened an account in a period, and what they have done since.

A new account is a bet the desk made on somebody. The useful view is not the list of names
but the list with what came of it: how much stock they took, what they still hold and what
deposit is on the books against them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class NewParty:
    """One account opened in the period and how it has traded."""

    party_code: str
    party_name: str
    role: str
    opened_on: date
    movements: int
    quantity_out: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "role": self.role,
            "opened_on": self.opened_on.isoformat(),
            "movements": self.movements,
            "quantity_out": self.quantity_out,
            "value_cents": self.value_cents,
        }


def new_parties(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[NewParty, ...]:
    """Every account opened in the period, the one holding most first.

    Both the movement count and the stock are read at the end of the period: a page about the
    accounts opened in November is about November, and reading it against today's holdings
    would count every delivery the new customer took afterwards.
    """
    rows = connection.execute(
        """
        SELECT p.id, p.code, p.name, p.role, p.created_at,
               (SELECT COUNT(*) FROM movements AS m
                WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                  AND m.occurred_on <= :until)
        FROM parties AS p
        WHERE date(p.created_at) >= :since AND date(p.created_at) <= :until
        ORDER BY p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=until):
        bucket = held.setdefault(holding.party_id, [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    out = [
        NewParty(
            party_code=str(row[1]),
            party_name=str(row[2]),
            role=str(row[3]),
            opened_on=date.fromisoformat(str(row[4])[:10]),
            movements=int(row[5]),
            quantity_out=held.get(str(row[0]), [0, 0])[0],
            value_cents=held.get(str(row[0]), [0, 0])[1],
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.value_cents, item.party_code))
    return tuple(out)
