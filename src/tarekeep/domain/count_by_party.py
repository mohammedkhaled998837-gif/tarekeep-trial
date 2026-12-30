"""When each customer's site was last counted.

Stock sitting at a customer's site is the stock the depot can least see, so a site nobody has
counted in a year is a claim nobody has checked. This reads the last posted count per site and
how long ago it was.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class SiteCount:
    """One customer site and its last posted count."""

    party_code: str
    party_name: str
    counts: int
    last_counted_on: date | None
    quantity: int = 0
    value_cents: int = 0

    def days_since(self, on: date) -> int | None:
        """How long since the site was last counted."""
        if self.last_counted_on is None:
            return None
        return (on - self.last_counted_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "counts": self.counts,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "last_counted_on": None
            if self.last_counted_on is None
            else self.last_counted_on.isoformat(),
            "days": self.days_since(on),
        }


def count_by_party(connection: sqlite3.Connection, *, on: date) -> tuple[SiteCount, ...]:
    """Every customer holding stock on the day, the site counted longest ago first.

    The stock is what the site held on the day, and the counts are the ones posted by then: a
    count posted in December did not happen in November, and a lot emptied in December was
    still sitting at the site when November's list was drawn.
    """
    rows = connection.execute(
        """
        SELECT p.id, p.code, p.name,
               (SELECT COUNT(*) FROM count_sessions AS c
                 WHERE c.location_party_id = p.id AND c.posted_at IS NOT NULL
                   AND substr(c.posted_at, 1, 10) <= :on) AS counts,
               (SELECT MAX(c.posted_at) FROM count_sessions AS c
                 WHERE c.location_party_id = p.id AND c.posted_at IS NOT NULL
                   AND substr(c.posted_at, 1, 10) <= :on) AS last_posted
        FROM parties AS p
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=on):
        bucket = held.setdefault(holding.party_id, [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    out = [
        SiteCount(
            party_code=str(row[1]),
            party_name=str(row[2]),
            counts=int(row[3]),
            quantity=held.get(str(row[0]), [0, 0])[0],
            value_cents=held.get(str(row[0]), [0, 0])[1],
            last_counted_on=None if row[4] is None else date.fromisoformat(str(row[4])[:10]),
        )
        for row in rows
        if str(row[0]) in held
    ]
    out.sort(
        key=lambda item: (
            item.last_counted_on is not None,
            item.last_counted_on or date.min,
            item.party_code,
        )
    )
    return tuple(out)
