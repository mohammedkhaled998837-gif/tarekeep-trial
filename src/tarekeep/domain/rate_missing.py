"""Customers holding stock at a price nobody agreed with them.

A party rate is what the desk agreed; without one the list price applies. That is fine until
the desk believes it agreed something and the ledger quietly charged the list, so this reads
the customers holding stock with no agreed rate for the type they hold.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class MissingRate:
    """One customer holding a type with no agreed rate on the book."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    list_cents: int

    @property
    def value_cents(self) -> int:
        """What the holding carries at the list price."""
        return self.list_cents * self.quantity

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "quantity": self.quantity,
            "list_cents": self.list_cents,
            "value_cents": self.value_cents,
        }


def missing_rates(connection: sqlite3.Connection, *, on: date) -> tuple[MissingRate, ...]:
    """Every holding with no agreed rate that stood on the day, the biggest first.

    The lots are read as they stood on the day: an agreed rate added last week does not change
    what was missing in March. Lots that went out at different prices are a row each, so the
    value is what the customer really carries.
    """
    agreed = {
        (str(row[0]), str(row[1]))
        for row in connection.execute(
            """
            SELECT party_id, container_type_id FROM party_rates WHERE effective_from <= :on
            """,
            {"on": on.isoformat()},
        ).fetchall()
    }
    names = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute("SELECT id, code, name FROM parties").fetchall()
    }
    types = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, code FROM container_types").fetchall()
    }
    held: dict[tuple[str, str, int], int] = {}
    for lot in outstanding_as_of(connection, on=on):
        at_price = (lot.party_id, lot.type_id, lot.rate_cents)
        held[at_price] = held.get(at_price, 0) + lot.quantity_outstanding
    rows = [
        (
            names.get(party_id, ("", ""))[0],
            names.get(party_id, ("", ""))[1],
            types.get(type_id, ""),
            quantity,
            rate_cents,
        )
        for (party_id, type_id, rate_cents), quantity in held.items()
        if (party_id, type_id) not in agreed
    ]
    out = [
        MissingRate(
            party_code=str(row[0]),
            party_name=str(row[1]),
            type_code=str(row[2]),
            quantity=int(row[3]),
            list_cents=int(row[4]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-item.value_cents, item.party_code))
    return tuple(out)
