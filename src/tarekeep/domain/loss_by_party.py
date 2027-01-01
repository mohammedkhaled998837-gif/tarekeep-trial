"""Who keeps losing the depot's containers.

The loss report by type says which stock goes; this says whose hands it goes through. A customer
who loses crates month after month is either careless with them or lending them out, and both
are conversations the depot wants to have with a name attached, not with a total.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.losses import group_losses, loss_reading

OUT_OF_SERVICE = ("loss", "damage", "scrap")


@dataclass(frozen=True)
class PartyLoss:
    """One customer's losses over the period, split by how the stock left."""

    party_code: str
    party_name: str
    value_cents: int
    lost: int
    damaged: int
    scrapped: int
    entries: int

    @property
    def total(self) -> int:
        """How many containers this customer cost the pool."""
        return self.lost + self.scrapped

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "lost": self.lost,
            "damaged": self.damaged,
            "scrapped": self.scrapped,
            "entries": self.entries,
            "total": self.total,
            "value_cents": self.value_cents,
        }


def losses_by_party(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PartyLoss, ...]:
    """Every customer who lost containers in the period, the worst first."""
    groups = group_losses(
        loss_reading(connection, since=since, until=until), "party_code", "party_name"
    )
    out = [
        PartyLoss(
            code, name, item.value_cents, item.lost, item.damaged, item.scrapped, item.entries
        )
        for (code, name), item in groups.items()
    ]
    out.sort(key=lambda item: (-item.total, item.party_code))
    return tuple(out)
