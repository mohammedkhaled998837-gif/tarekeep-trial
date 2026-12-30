"""How much of what a customer takes actually comes back.

Deposit money hides a slow leak: a customer who takes a hundred crates a month and brings back
ninety is not a customer who returns nothing, they are a customer whose stock is quietly becoming
theirs. This reads the returns against the issues per customer, so the ones who keep what they take
come up before the deposit is written off.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

HUNDRED = 100


@dataclass(frozen=True)
class ReturnRate:
    """One customer's returns measured against what they were issued."""

    party_code: str
    party_name: str
    issued: int
    returned: int

    @property
    def rate(self) -> float:
        """Containers back for every hundred issued."""
        return self.returned * HUNDRED / self.issued if self.issued else 0.0

    @property
    def kept(self) -> int:
        """Containers issued and not yet back."""
        return self.issued - self.returned

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "issued": self.issued,
            "returned": self.returned,
            "kept": self.kept,
            "rate": round(self.rate, 1),
        }


def party_return_rates(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ReturnRate, ...]:
    """Every customer issued stock in the period, the weakest return rate first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name,
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'return' THEN m.quantity ELSE 0 END), 0)
        FROM movements AS m
        JOIN parties AS p
          ON p.id = CASE WHEN m.kind = 'issue' THEN m.to_party_id ELSE m.from_party_id END
        WHERE m.kind IN ('issue', 'return')
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY p.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        ReturnRate(
            party_code=str(row[0]),
            party_name=str(row[1]),
            issued=int(row[2]),
            returned=int(row[3]),
        )
        for row in rows
        if int(row[2]) > 0
    ]
    out.sort(key=lambda item: (item.rate, -item.issued, item.party_code))
    return tuple(out)
