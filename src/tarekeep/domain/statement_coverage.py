"""Which customers a period's statements never reached.

A statement run is issued per party and skips the ones already covered, so a customer added
halfway through the month, or one whose ledger did not reconcile on the day of the run, ends
up with no statement for that period and nobody notices until they ask. This reads the
parties that traded in a period and says which of them have no statement covering it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Uncovered:
    """One customer who traded in the period with no statement for it."""

    party_code: str
    party_name: str
    movements: int
    quantity: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "movements": self.movements,
            "quantity": self.quantity,
        }


def uncovered_parties(
    connection: sqlite3.Connection, *, period_start: date, period_end: date
) -> list[Uncovered]:
    """Customers who moved stock in the period and hold no statement covering it.

    A superseded statement still counts as covering the period: it was issued and then
    replaced, and the replacement covers the same days. An account switched off since is
    listed as well: it traded in the period, and ``statements generate`` still writes its page.
    """
    rows = connection.execute(
        """
        SELECT p.code, p.name,
               COUNT(m.id) AS movements,
               COALESCE(SUM(m.quantity), 0) AS quantity
        FROM parties AS p
        JOIN movements AS m ON m.from_party_id = p.id OR m.to_party_id = p.id
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
          AND NOT EXISTS (
              SELECT 1 FROM statements AS s
              WHERE s.party_id = p.id
                AND s.period_start <= :since
                AND s.period_end >= :until
          )
        GROUP BY p.id
        ORDER BY p.code
        """,
        {"since": to_iso_date(period_start), "until": to_iso_date(period_end)},
    ).fetchall()
    return [
        Uncovered(
            party_code=str(row[0]),
            party_name=str(row[1]),
            movements=int(row[2]),
            quantity=int(row[3]),
        )
        for row in rows
    ]
