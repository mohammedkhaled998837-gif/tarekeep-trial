"""How often each customer actually pays.

A customer who settles weekly and one who settles twice a year can carry the same balance,
and only one of them is a problem when the balance grows. This reads the gaps between a
customer's settlements over the book, so the desk can tell a habit from a rescue.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class Cadence:
    """One customer's settlement rhythm."""

    party_code: str
    party_name: str
    receipts: int
    first_on: date
    last_on: date
    total_gap_days: int

    @property
    def average_gap_days(self) -> float:
        """The average wait between one receipt and the next."""
        return self.total_gap_days / (self.receipts - 1) if self.receipts > 1 else 0.0

    def days_since_last(self, on: date) -> int:
        """How long since the customer last paid."""
        return (on - self.last_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "receipts": self.receipts,
            "first_on": self.first_on.isoformat(),
            "last_on": self.last_on.isoformat(),
            "average_gap_days": round(self.average_gap_days, 1),
            "days_since_last": self.days_since_last(on),
        }


def settlement_cadence(
    connection: sqlite3.Connection, *, on: date, minimum: int = 2
) -> tuple[Cadence, ...]:
    """Every customer with at least the minimum receipts by the day, the slowest payer first.

    A receipt taken in December was not taken in November, so a page about the pace customers
    pay at has to leave it out: the gap it would close is a gap the depot had not seen yet.

    Only money the customer brought counts: a refund is the depot paying, and a receipt that
    was corrected was not money the customer left with the depot, so neither says anything
    about how often they pay.
    """
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, COUNT(*), MIN(s.occurred_on), MAX(s.occurred_on)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on <= :on
          AND {live_collected("s", ":on")}
        GROUP BY p.id
        HAVING COUNT(*) >= :minimum
        """,
        {"minimum": minimum, "on": to_iso_date(on)},
    ).fetchall()
    out: list[Cadence] = []
    for party_code, party_name, receipts, first_on, last_on in rows:
        first = date.fromisoformat(str(first_on))
        last = date.fromisoformat(str(last_on))
        out.append(
            Cadence(
                party_code=str(party_code),
                party_name=str(party_name),
                receipts=int(receipts),
                first_on=first,
                last_on=last,
                total_gap_days=(last - first).days,
            )
        )
    out.sort(key=lambda item: (-item.average_gap_days, item.party_code))
    return tuple(out)
