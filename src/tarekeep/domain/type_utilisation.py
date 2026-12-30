"""How much of each container type is actually working.

A hundred crates on the books is not a hundred crates earning. What matters is how many are
out with customers, how many are standing on site, and how many are in for repair: a type at
forty per cent utilisation is a deposit tied up in the yard. This reads the split per type,
worst utilisation first, so the stack in the corner has a number beside it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Utilisation:
    """One type's containers, split by where they are."""

    type_code: str
    type_name: str
    out_with_parties: int
    on_site: int
    in_repair: int

    @property
    def total(self) -> int:
        """Everything the depot holds of this type."""
        return self.out_with_parties + self.on_site + self.in_repair

    @property
    def share_out(self) -> float:
        """The part of the type that is out working."""
        return self.out_with_parties / self.total if self.total else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "out_with_parties": self.out_with_parties,
            "on_site": self.on_site,
            "in_repair": self.in_repair,
            "total": self.total,
            "share_out": round(self.share_out, 4),
        }


def utilisation(connection: sqlite3.Connection) -> list[Utilisation]:
    """The working share of every active type, the least used first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               (SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
                 WHERE h.type_id = t.id),
               (SELECT COUNT(*) FROM containers AS c
                 WHERE c.type_id = t.id AND c.state = 'available' AND c.retired_on IS NULL)
             + (SELECT COALESCE(SUM(b.quantity), 0) FROM pool_balances AS b
                 WHERE b.type_id = t.id AND b.party_id IS NULL),
               (SELECT COUNT(*) FROM containers AS c
                 WHERE c.type_id = t.id AND c.state = 'quarantined' AND c.retired_on IS NULL)
        FROM container_types AS t
        WHERE t.active = 1
        ORDER BY t.code
        """
    ).fetchall()
    out = [
        Utilisation(
            type_code=str(row[0]),
            type_name=str(row[1]),
            out_with_parties=int(row[2]),
            on_site=int(row[3]),
            in_repair=int(row[4]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (item.share_out, -item.total, item.type_code))
    return out
