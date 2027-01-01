"""Who keeps losing the depot's containers.

The loss report by type says which stock goes; this says whose hands it goes through. A customer
who loses crates month after month is either careless with them or lending them out, and both
are conversations the depot wants to have with a name attached, not with a total.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement

OUT_OF_SERVICE = ("loss", "damage", "scrap")


@dataclass(frozen=True)
class PartyLoss:
    """One customer's losses over the period, split by how the stock left."""

    party_code: str
    party_name: str
    lost: int
    damaged: int
    scrapped: int
    entries: int

    @property
    def total(self) -> int:
        """How many containers this customer cost the pool."""
        return self.lost + self.damaged + self.scrapped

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
        }


def losses_by_party(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PartyLoss, ...]:
    """Every customer who lost containers in the period, the worst first."""
    rows = connection.execute(
        f"""
        SELECT COALESCE(p.code, '-'), COALESCE(p.name, 'the depot'), m.kind,
               COALESCE(SUM(m.quantity), 0), COUNT(*)
        FROM movements AS m
        LEFT JOIN parties AS p ON p.id = m.from_party_id
        WHERE {live_movement("m", ":until")}
          AND m.kind IN ('loss', 'damage', 'scrap')
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY COALESCE(p.id, '-'), m.kind
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    buckets: dict[tuple[str, str], dict[str, int]] = {}
    for code, name, kind, quantity, entries in rows:
        bucket = buckets.setdefault((str(code), str(name)), {})
        bucket[str(kind)] = int(quantity)
        bucket["entries"] = bucket.get("entries", 0) + int(entries)
    out = [
        PartyLoss(
            party_code=code,
            party_name=name,
            lost=bucket.get("loss", 0),
            damaged=bucket.get("damage", 0),
            scrapped=bucket.get("scrap", 0),
            entries=bucket.get("entries", 0),
        )
        for (code, name), bucket in buckets.items()
    ]
    out.sort(key=lambda item: (-item.total, item.party_code))
    return tuple(out)
