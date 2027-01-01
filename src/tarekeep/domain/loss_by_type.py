"""What left the pool, by container type.

The losses report says where containers went; this says which types go. A depot that
loses trays twice as often as crates has a handling problem in one corner of the yard,
and that is a different conversation from "we lost forty pounds of deposit this month".
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.losses import group_losses, loss_reading

OUT_OF_SERVICE = ("loss", "damage", "scrap")


@dataclass(frozen=True)
class TypeLoss:
    """One type's losses over the period, split by how it left."""

    type_code: str
    type_name: str
    value_cents: int
    lost: int
    damaged: int
    scrapped: int

    @property
    def total(self) -> int:
        """How many containers of this type left the pool."""
        return self.lost + self.scrapped

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "lost": self.lost,
            "damaged": self.damaged,
            "scrapped": self.scrapped,
            "total": self.total,
            "value_cents": self.value_cents,
        }


def losses_by_type(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[TypeLoss, ...]:
    """Every type that lost containers in the period, the worst first."""
    groups = group_losses(
        loss_reading(connection, since=since, until=until), "type_code", "type_name"
    )
    out = [
        TypeLoss(code, name, item.value_cents, item.lost, item.damaged, item.scrapped)
        for (code, name), item in groups.items()
    ]
    out.sort(key=lambda item: (-item.total, item.type_code))
    return tuple(out)
