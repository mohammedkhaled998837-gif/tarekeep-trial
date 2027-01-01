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
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.party_rates import charge_cents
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


def count_prices(
    connection: sqlite3.Connection,
    *,
    session_id: str,
    type_id: str,
    party_id: str | None,
    variance: int,
    on: date,
    posted: bool,
) -> list[tuple[int, int]]:
    """Signed quantities by actual price. Unposted shortages estimate the same FIFO lots."""
    if party_id is None:
        return [(variance, rate_on(list_rates(connection).get(type_id), on))]
    if posted:
        return [
            (int(row[0]), int(row[1]))
            for row in connection.execute(
                """SELECT -c.quantity,h.rate_cents FROM movements m
               JOIN holding_consumptions c ON c.movement_id=m.id
               JOIN deposit_holdings h ON h.id=c.holding_id
               WHERE m.reference=:ref AND m.type_id=:type AND m.from_party_id=:party
                 AND m.kind='loss'
               UNION ALL
               SELECT h.quantity_issued,h.rate_cents FROM movements m
               JOIN deposit_holdings h ON h.issue_movement_id=m.id
               WHERE m.reference=:ref AND m.type_id=:type AND m.to_party_id=:party
                 AND m.kind='issue'""",
                {"ref": f"count {session_id}", "party": party_id, "type": type_id},
            )
        ]
    if variance >= 0:
        return [(variance, charge_cents(connection, party_id=party_id, type_id=type_id, on=on))]
    prices = []
    for lot in outstanding_as_of(connection, on=on):
        if lot.party_id == party_id and lot.type_id == type_id and variance < 0:
            take = min(lot.quantity_outstanding, -variance)
            prices.append((-take, lot.rate_cents))
            variance += take
    return prices


def count_values(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[CountValue, ...]:
    """Posted variances in the period, the biggest money difference first."""
    rows = connection.execute(
        """
        SELECT COALESCE(p.code, '-'), COALESCE(p.name, 'the depot'), t.code, t.id,
               l.variance_quantity,date(c.posted_at),c.id,p.id
        FROM count_lines AS l
        JOIN count_sessions AS c ON c.id = l.session_id
        JOIN container_types AS t ON t.id = l.type_id
        LEFT JOIN parties AS p ON p.id = c.location_party_id
        WHERE c.posted_at IS NOT NULL
          AND l.variance_quantity IS NOT NULL AND l.variance_quantity != 0
          AND date(c.posted_at) >= :since AND date(c.posted_at) <= :until
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    totals: dict[tuple[str, str, str, int], int] = {}
    for code, name, typ, type_id, variance, day, session, party in rows:
        for qty, rate in count_prices(
            connection,
            session_id=session,
            type_id=type_id,
            party_id=party,
            variance=variance,
            on=date.fromisoformat(day),
            posted=True,
        ):
            key = (code, name, typ, rate)
            totals[key] = totals.get(key, 0) + qty
    out = [
        CountValue(code, name, typ, qty, rate) for (code, name, typ, rate), qty in totals.items()
    ]
    out.sort(key=lambda item: (-abs(item.value_cents), item.party_code, item.type_code))
    return tuple(out)
