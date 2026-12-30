"""Customers charged less than the list rate, and what that costs.

An agreed rate below the list is a decision the desk made and should be able to see the size of.
This reads the stock each customer still holds at the rate they were charged, the list rate for
the same type on the same day, and the difference, so a discount book stops being invisible.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.rate_lookup import list_rates, rate_on


@dataclass(frozen=True)
class RateDiscount:
    """One customer's stock held below the list rate for its type."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    rate_cents: int
    list_cents: int

    @property
    def gap_cents(self) -> int:
        """What the difference comes to on the stock still out."""
        return (self.list_cents - self.rate_cents) * self.quantity

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "quantity": self.quantity,
            "rate_cents": self.rate_cents,
            "list_cents": self.list_cents,
            "gap_cents": self.gap_cents,
        }


def rate_discounts(connection: sqlite3.Connection, *, on: date) -> tuple[RateDiscount, ...]:
    """Stock held below the list rate on a day, the biggest gap first.

    The quantity is what was still out of each lot on that day, not what is out of it now:
    a customer who brought the last of a discounted lot back in December was still holding
    it at the discount in November, and the discount that was actually given then is the
    number this report is about.
    """
    codes = {
        str(row[0]): (str(row[1]), str(row[2]))
        for row in connection.execute(
            """
            SELECT p.id, p.code, p.name FROM parties AS p
            """
        ).fetchall()
    }
    type_codes = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    rates = list_rates(connection)
    totals: dict[tuple[str, str, str], list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        rate_cents = holding.rate_cents
        quantity = holding.quantity_outstanding
        code, name = codes[holding.party_id]
        type_code = type_codes[holding.type_id]
        issued_on = holding.issued_on
        listed = rate_on(rates.get(holding.type_id), issued_on)
        if listed is None or rate_cents >= listed:
            continue
        key = (str(code), str(name), str(type_code))
        bucket = totals.setdefault(key, [0, rate_cents, listed])
        bucket[0] += quantity
    out = [
        RateDiscount(
            party_code=code,
            party_name=name,
            type_code=type_code,
            quantity=bucket[0],
            rate_cents=bucket[1],
            list_cents=bucket[2],
        )
        for (code, name, type_code), bucket in totals.items()
    ]
    out.sort(key=lambda item: (-item.gap_cents, item.party_code, item.type_code))
    return tuple(out)
