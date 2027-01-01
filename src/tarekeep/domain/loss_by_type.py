"""What left the pool, by container type.

The losses report says where containers went; this says which types go. A depot that
loses trays twice as often as crates has a handling problem in one corner of the yard,
and that is a different conversation from "we lost forty pounds of deposit this month".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement

OUT_OF_SERVICE = ("loss", "damage", "scrap")


@dataclass(frozen=True)
class TypeLoss:
    """One type's losses over the period, split by how it left."""

    type_code: str
    type_name: str
    lost: int
    damaged: int
    scrapped: int

    @property
    def total(self) -> int:
        """How many containers of this type left the pool."""
        return self.lost + self.damaged + self.scrapped

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "lost": self.lost,
            "damaged": self.damaged,
            "scrapped": self.scrapped,
            "total": self.total,
        }


def losses_by_type(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeLoss, ...]:
    """Every type that lost containers in the period, the worst first."""
    rows = connection.execute(
        f"""
        SELECT t.code, t.name, m.kind, COALESCE(SUM(m.quantity), 0)
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE {live_movement("m", ":until")}
          AND m.kind IN ('loss', 'damage', 'scrap')
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY t.id, m.kind
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    totals: dict[tuple[str, str], dict[str, int]] = {}
    for code, name, kind, quantity in rows:
        bucket = totals.setdefault((str(code), str(name)), {})
        bucket[str(kind)] = int(quantity)
    out = [
        TypeLoss(
            type_code=code,
            type_name=name,
            lost=bucket.get("loss", 0),
            damaged=bucket.get("damage", 0),
            scrapped=bucket.get("scrap", 0),
        )
        for (code, name), bucket in totals.items()
    ]
    out.sort(key=lambda item: (-item.total, item.type_code))
    return tuple(out)
