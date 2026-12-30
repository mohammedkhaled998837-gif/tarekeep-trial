"""What each customer is actually holding, type by type.

A party that holds one type is easy to serve and easy to chase; a party holding five is a
different account. This reads the stock still out per customer and type, with each type's
share of what that customer holds, so the desk can see the shape of the book.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class MixLine:
    """One type's part of what a customer holds."""

    type_code: str
    quantity: int
    value_cents: int

    def share(self, total: int) -> float:
        """The part of the customer's stock this type makes up."""
        return self.quantity / total if total else 0.0

    def payload(self, total: int) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "share": round(self.share(total), 4),
        }


@dataclass(frozen=True)
class PartyMix:
    """One customer and the types they hold."""

    party_code: str
    party_name: str
    lines: tuple[MixLine, ...]

    @property
    def quantity(self) -> int:
        """How many containers the customer holds."""
        return sum(line.quantity for line in self.lines)

    @property
    def value_cents(self) -> int:
        """What that stock carries in deposit."""
        return sum(line.value_cents for line in self.lines)

    def payload(self) -> dict[str, object]:
        """The customer as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "types": [line.payload(self.quantity) for line in self.lines],
        }


def party_mix(connection: sqlite3.Connection) -> tuple[PartyMix, ...]:
    """Every customer holding stock, the biggest holder first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, t.code, SUM(h.quantity_outstanding),
               SUM(h.quantity_outstanding * h.rate_cents)
        FROM deposit_holdings AS h
        JOIN parties AS p ON p.id = h.party_id
        JOIN container_types AS t ON t.id = h.type_id
        WHERE h.quantity_outstanding > 0
        GROUP BY p.id, t.id
        ORDER BY p.code, t.code
        """
    ).fetchall()
    by_party: dict[tuple[str, str], list[MixLine]] = {}
    for party_code, party_name, type_code, quantity, value in rows:
        by_party.setdefault((str(party_code), str(party_name)), []).append(
            MixLine(type_code=str(type_code), quantity=int(quantity), value_cents=int(value))
        )
    out = [
        PartyMix(party_code=code, party_name=name, lines=tuple(lines))
        for (code, name), lines in by_party.items()
    ]
    out.sort(key=lambda item: (-item.quantity, item.party_code))
    return tuple(out)
