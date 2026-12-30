"""Customers the depot cannot ring.

Every chase list ends with a phone number. When a customer was keyed without one, the list
says their name and stops: nobody can call, and the money or the crates sit until they walk
in. This reads the active customers holding something with no phone and no email on file,
with what they are holding, so the gap is filled while the account is still small.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of
from tarekeep.domain.settlement_queries import cash_held_as_of


@dataclass(frozen=True)
class ContactGap:
    """One unreachable customer and what is standing against them."""

    party_code: str
    party_name: str
    containers_out: int
    value_cents: int
    cash_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "containers_out": self.containers_out,
            "value_cents": self.value_cents,
            "cash_cents": self.cash_cents,
        }


def contact_gaps(connection: sqlite3.Connection, *, on: date) -> list[ContactGap]:
    """Active customers with something standing and no way to reach them."""

    parties = connection.execute(
        """
        SELECT id, code, name FROM parties
        WHERE active = 1
          AND COALESCE(TRIM(phone), '') = ''
          AND COALESCE(TRIM(email), '') = ''
        ORDER BY code
        """
    ).fetchall()
    held: dict[str, tuple[int, int]] = {}
    for (party_id, _type_id), (quantity, value) in liability_as_of(connection, on=on).items():
        previous = held.get(party_id, (0, 0))
        held[party_id] = (previous[0] + quantity, previous[1] + value)
    out: list[ContactGap] = []
    for row in parties:
        party_id = str(row[0])
        containers, value = held.get(party_id, (0, 0))
        cash = cash_held_as_of(connection, on=on, party_id=party_id)
        if not containers and not cash:
            continue
        out.append(
            ContactGap(
                party_code=str(row[1]),
                party_name=str(row[2]),
                containers_out=containers,
                value_cents=value,
                cash_cents=cash,
            )
        )
    out.sort(key=lambda item: (-item.value_cents, -item.cash_cents, item.party_code))
    return out
