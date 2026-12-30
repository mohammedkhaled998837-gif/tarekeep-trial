"""Containers that have been out with a customer too long.

Ageing groups the deposit into buckets; it does not name the customer to ring. This reads the
open holdings that have passed a threshold and lists them one by one, oldest first, with the
party, the type, the quantity and what the deposit is worth, so a chase list comes out of the
ledger instead of a memory of who has had the crates since spring.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class LateReturn:
    """One lot that has been out past the threshold."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    issued_on: date
    days_out: int
    value_cents: int
    phone: str | None
    email: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "quantity": self.quantity,
            "issued_on": to_iso_date(self.issued_on),
            "days_out": self.days_out,
            "value_cents": self.value_cents,
            "phone": self.phone,
            "email": self.email,
        }


def late_returns(
    connection: sqlite3.Connection, *, today: date, over_days: int = 30
) -> list[LateReturn]:
    """Open lots older than the threshold on the day, the oldest first.

    The chase is about what was still out of each lot on the day it is run: a lot emptied by
    a return in December is not a late return in November, and the quantity chased is the
    quantity that was out then, not the quantity the ledger records now.
    """
    parties = {
        str(row[0]): (str(row[1]), str(row[2]), row[3], row[4])
        for row in connection.execute(
            "SELECT p.id, p.code, p.name, p.phone, p.email FROM parties AS p"
        ).fetchall()
    }
    types = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT t.id, t.code FROM container_types AS t").fetchall()
    }
    out: list[LateReturn] = []
    for holding in outstanding_as_of(connection, on=today):
        days = (today - holding.issued_on).days
        if days < over_days:
            continue
        code, name, phone, email = parties[holding.party_id]
        out.append(
            LateReturn(
                party_code=code,
                party_name=name,
                type_code=types[holding.type_id],
                quantity=holding.quantity_outstanding,
                issued_on=holding.issued_on,
                days_out=days,
                value_cents=holding.quantity_outstanding * holding.rate_cents,
                phone=None if phone is None else str(phone),
                email=None if email is None else str(email),
            )
        )
    return out
