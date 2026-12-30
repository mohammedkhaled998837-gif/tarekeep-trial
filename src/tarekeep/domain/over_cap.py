"""Customers carrying more deposit than their cap allows right now.

A cap is checked when stock goes out, so a customer can be over it without a single issue being
refused: a rate rise, a transfer or a correction can push them past. This reads the parties who
are over the cap in force today, and by how much.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import liability_as_of


@dataclass(frozen=True)
class OverCap:
    """One customer carrying more than their cap."""

    party_code: str
    party_name: str
    owed_cents: int
    cap_cents: int

    @property
    def over_cents(self) -> int:
        """How far past the cap the customer stands."""
        return self.owed_cents - self.cap_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "owed_cents": self.owed_cents,
            "cap_cents": self.cap_cents,
            "over_cents": self.over_cents,
        }


def over_cap(connection: sqlite3.Connection, *, on: date) -> tuple[OverCap, ...]:
    """Every customer past their cap on the day, the furthest past first."""
    owed: dict[str, int] = {}
    for (party_id, _type_id), (_quantity, value) in liability_as_of(connection, on=on).items():
        owed[party_id] = owed.get(party_id, 0) + value
    rows = connection.execute(
        """
        SELECT p.id, p.code, p.name,
               (SELECT l.limit_cents FROM party_deposit_limits AS l
                WHERE l.party_id = p.id AND l.effective_from <= :on
                ORDER BY l.effective_from DESC, l.id DESC LIMIT 1) AS cap
        FROM parties AS p
        """,
        {"on": on.isoformat()},
    ).fetchall()
    out = [
        OverCap(
            party_code=str(row[1]),
            party_name=str(row[2]),
            owed_cents=owed.get(str(row[0]), 0),
            cap_cents=int(row[3]),
        )
        for row in rows
        if row[3] is not None and owed.get(str(row[0]), 0) > int(row[3])
    ]
    out.sort(key=lambda item: (-item.over_cents, item.party_code))
    return tuple(out)
