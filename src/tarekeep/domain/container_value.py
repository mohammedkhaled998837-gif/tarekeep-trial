"""What the pool is worth, split between the yard and the street.

The utilisation report counts containers; the exposure report values what is out. Neither
says what the whole pool is worth and how much of that value is standing in the yard earning
nothing. This reads each type's containers at its current deposit rate and splits the value
between the ones out with customers and the ones still on site.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of, pool_on_site_as_of


@dataclass(frozen=True)
class TypeValue:
    """One type's containers, valued at its current deposit rate."""

    type_code: str
    type_name: str
    rate_cents: int
    out_with_parties: int
    on_site: int

    @property
    def out_value_cents(self) -> int:
        """What the containers out with customers are worth."""
        return self.out_with_parties * self.rate_cents

    @property
    def site_value_cents(self) -> int:
        """What the containers standing on site are worth."""
        return self.on_site * self.rate_cents

    @property
    def total_value_cents(self) -> int:
        """What the whole type is worth at today's deposit."""
        return self.out_value_cents + self.site_value_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "rate_cents": self.rate_cents,
            "out_with_parties": self.out_with_parties,
            "on_site": self.on_site,
            "out_value_cents": self.out_value_cents,
            "site_value_cents": self.site_value_cents,
            "total_value_cents": self.total_value_cents,
        }


def container_values(connection: sqlite3.Connection, *, on: date) -> list[TypeValue]:
    """Every active type holding stock on the day, worth the most first.

    The counts and the price are both read on the day: a container bought last week was not
    part of the pool in June, and a price raised since is not the price June's stock carried.
    """
    rows = connection.execute(
        """
        SELECT t.id AS type_id, t.code AS code, t.name AS name,
               COALESCE((SELECT r.deposit_cents FROM deposit_rates AS r
                          WHERE r.container_type_id = t.id AND r.effective_from <= :on
                          ORDER BY r.effective_from DESC LIMIT 1), 0) AS rate_cents
        FROM container_types AS t
        WHERE t.active = 1
        ORDER BY t.code
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    on_site = pool_on_site_as_of(connection, on=on)
    out: dict[str, int] = {}
    for holding in outstanding_as_of(connection, on=on):
        out[holding.type_id] = out.get(holding.type_id, 0) + holding.quantity_outstanding
    found = [
        TypeValue(
            type_code=str(row["code"]),
            type_name=str(row["name"]),
            rate_cents=int(row["rate_cents"]),
            out_with_parties=out.get(str(row["type_id"]), 0),
            on_site=on_site.get(str(row["type_id"]), 0),
        )
        for row in rows
    ]
    found = [item for item in found if item.out_with_parties or item.on_site]
    found.sort(key=lambda item: (-item.total_value_cents, item.type_code))
    return found


def pool_value_as_of(connection: sqlite3.Connection, *, on: date) -> int:
    """What the whole pool was worth in deposit on a day.

    The pool is what stands in the depot plus what is out with customers, valued at the price
    in force for each type on that day. Reading today's pool against an older day mixes two
    books: a container bought last week is not part of what the yard was worth in June, and a
    price raised since is not the price the crates carried then.
    """
    rates = connection.execute(
        """
        SELECT r.container_type_id AS type_id, r.deposit_cents AS cents
        FROM deposit_rates AS r
        WHERE r.effective_from <= :on
          AND r.effective_from = (
              SELECT MAX(x.effective_from) FROM deposit_rates AS x
              WHERE x.container_type_id = r.container_type_id AND x.effective_from <= :on
          )
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    price = {str(row["type_id"]): int(row["cents"]) for row in rates}
    on_site = pool_on_site_as_of(connection, on=on)
    out: dict[str, int] = {}
    for holding in outstanding_as_of(connection, on=on):
        out[holding.type_id] = out.get(holding.type_id, 0) + holding.quantity_outstanding
    total = 0
    for type_id in set(on_site) | set(out):
        total += (on_site.get(type_id, 0) + out.get(type_id, 0)) * price.get(type_id, 0)
    return total
