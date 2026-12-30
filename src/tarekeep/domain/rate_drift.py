"""Where a customer's agreed deposit has drifted from the published one.

A party rate is an agreement: this bakery pays three pounds a crate while the price list
says five. Agreements outlive price changes, so the gap between what a party is charged
and what the list says is either a discount somebody meant to give or a rate nobody
revisited. This reads both sides as they stood on a day and shows the difference.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class RateDrift:
    """One party's agreed rate against the published rate for the same type."""

    party_code: str
    party_name: str
    type_code: str
    agreed_cents: int
    published_cents: int
    since: date

    @property
    def difference_cents(self) -> int:
        """What the agreement sits below (or above) the published price."""
        return self.agreed_cents - self.published_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "agreed_cents": self.agreed_cents,
            "published_cents": self.published_cents,
            "difference_cents": self.difference_cents,
            "since": self.since.isoformat(),
        }


def _agreed_rates(
    connection: sqlite3.Connection, *, on: date
) -> dict[tuple[str, str], tuple[int, str]]:
    """The newest agreed rate per party and type that stood on the day, in cents."""
    rows = connection.execute(
        """
        SELECT party_id, container_type_id, deposit_cents, effective_from
        FROM party_rates
        WHERE effective_from <= :on
        ORDER BY effective_from, id
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    latest: dict[tuple[str, str], tuple[int, str]] = {}
    for party_id, type_id, cents, effective_from in rows:
        latest[(str(party_id), str(type_id))] = (int(cents), str(effective_from))
    return latest


def _published_rates(connection: sqlite3.Connection, *, on: date) -> dict[str, int]:
    """The newest published deposit per type that stood on the day, in cents."""
    rows = connection.execute(
        """
        SELECT container_type_id, deposit_cents
        FROM deposit_rates
        WHERE effective_from <= :on
        ORDER BY effective_from, id
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    return {str(row[0]): int(row[1]) for row in rows}


def rate_drift(
    connection: sqlite3.Connection, *, on: date, include_matching: bool = False
) -> tuple[RateDrift, ...]:
    """Every agreed rate that differs from the published one, the widest gap first."""
    agreed = _agreed_rates(connection, on=on)
    if not agreed:
        return ()
    published = _published_rates(connection, on=on)
    names = {
        (str(row[0]), str(row[1])): (str(row[2]), str(row[3]), str(row[4]))
        for row in connection.execute(
            """
            SELECT r.party_id, r.container_type_id, p.code, p.name, t.code
            FROM party_rates AS r
            JOIN parties AS p ON p.id = r.party_id
            JOIN container_types AS t ON t.id = r.container_type_id
            GROUP BY r.party_id, r.container_type_id
            """
        ).fetchall()
    }
    out: list[RateDrift] = []
    for key, (cents, since) in agreed.items():
        list_cents = published.get(key[1])
        if list_cents is None:
            continue
        if not include_matching and cents == list_cents:
            continue
        party_code, party_name, type_code = names[key]
        out.append(
            RateDrift(
                party_code=party_code,
                party_name=party_name,
                type_code=type_code,
                agreed_cents=cents,
                published_cents=list_cents,
                since=date.fromisoformat(since),
            )
        )
    out.sort(key=lambda item: (item.difference_cents, item.party_code))
    return tuple(out)
