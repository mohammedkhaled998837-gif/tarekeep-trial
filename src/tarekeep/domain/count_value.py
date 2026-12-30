"""
The variance report counts containers: three crates short, four trays long. A
depot decides whether to chase a site on the money, not on the count, so this
reads the posted variances of a period at the deposit rate each type carried on
the day the count was posted, and totals what the differences came to per
customer and type.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date
from tarekeep.domain.rate_lookup import list_rates, rate_on


@dataclass(frozen=True)
class CountValue:
    """One site's posted variance on one type, in money."""

    party_code: str
    party_name: str
    type_code: str
    variance: int
    rate_cents: int

    @property
    def value_cents(self) -> int:
        """What the variance came to: short is money owed, long is money owed back."""
        return self.variance * self.rate_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "type": self.type_code,
            "variance": self.variance,
            "rate_cents": self.rate_cents,
            "value_cents": self.value_cents,
        }


def count_values(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[CountValue, ...]:
    """Posted variances in the period, the biggest money difference first."""
    rows = connection.execute(
        """
        SELECT COALESCE(p.code, '-'), COALESCE(p.name, 'the depot'), t.code, t.id,
               SUM(l.variance_quantity), MAX(date(c.posted_at))
        FROM count_lines AS l
        JOIN count_sessions AS c ON c.id = l.session_id
        JOIN container_types AS t ON t.id = l.type_id
        LEFT JOIN parties AS p ON p.id = c.location_party_id
        WHERE c.posted_at IS NOT NULL
          AND l.variance_quantity IS NOT NULL AND l.variance_quantity != 0
          AND date(c.posted_at) >= :since AND date(c.posted_at) <= :until
        GROUP BY COALESCE(p.id, '-'), t.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    rates = list_rates(connection)
    out = [
        CountValue(
            party_code=str(row[0]),
            party_name=str(row[1]),
            type_code=str(row[2]),
            variance=int(row[4]),
            rate_cents=rate_on(rates.get(str(row[3])), datetime.fromisoformat(str(row[5])).date()),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-abs(item.value_cents), item.party_code, item.type_code))
    return tuple(out)
