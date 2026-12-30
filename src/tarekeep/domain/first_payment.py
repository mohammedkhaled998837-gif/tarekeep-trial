"""How long a customer went before paying anything at all.

Payment speed reads the wait between a statement and the money. This reads the wait before
the first money: a customer who took stock in March and paid in September was carried for
six months on nothing but the deposit on the crates, and a customer who has never paid is
carried still. It is the first question a credit decision asks, and the ledger already
holds both dates.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class FirstPayment:
    """One customer's first issue and the first money that followed it."""

    party_code: str
    party_name: str
    first_issue_on: date
    first_paid_on: date | None

    @property
    def days(self) -> int | None:
        """Days from the first issue to the first payment, or nothing when none came."""
        if self.first_paid_on is None:
            return None
        return (self.first_paid_on - self.first_issue_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "first_issue_on": self.first_issue_on.isoformat(),
            "first_paid_on": None if self.first_paid_on is None else self.first_paid_on.isoformat(),
            "days": self.days,
        }


def first_payments(connection: sqlite3.Connection) -> tuple[FirstPayment, ...]:
    """Every customer that was ever issued stock, the ones who never paid first.

    A payment is a settlement of the collected kind: a refund is the depot paying, and a
    correction is a payment being taken back, and neither is money the customer brought. A
    receipt that was later corrected did not stay with the depot either, so it does not count
    as the day the customer first paid.
    """
    rows = connection.execute(
        f"""
        SELECT p.code, p.name,
               MIN(m.occurred_on) AS first_issue_on,
               (SELECT MIN(s.occurred_on) FROM settlements AS s
                 WHERE s.party_id = p.id AND {live_collected("s")}) AS first_paid_on
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        WHERE m.kind = 'issue'
        GROUP BY p.id
        ORDER BY first_paid_on IS NOT NULL, first_paid_on, p.code
        """
    ).fetchall()
    found = [
        FirstPayment(
            party_code=str(row[0]),
            party_name=str(row[1]),
            first_issue_on=date.fromisoformat(str(row[2])[:10]),
            first_paid_on=None if row[3] is None else date.fromisoformat(str(row[3])[:10]),
        )
        for row in rows
    ]
    return tuple(
        sorted(found, key=lambda item: (item.days is not None, -(item.days or 0), item.party_code))
    )
