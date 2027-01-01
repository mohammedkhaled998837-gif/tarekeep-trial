"""What each customer was charged in deposit, month by month.

A customer's balance says where they stand today; it does not say whether they are
still trading. This reads the issues of a stretch and values each one at the deposit
it actually opened, so a yard can see a customer going quiet in March rather than
noticing an empty balance in September. The value is the deposit charged on the day,
not today's price: a rate that moved since is a price for new stock.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class PartyMonth:
    """One customer in one month, and what the month's issues were charged at."""

    month: str
    party_code: str
    party_name: str
    issues: int
    quantity: int
    value_cents: int
    collected_cents: int = 0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "party": self.party_code,
            "name": self.party_name,
            "issues": self.issues,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
            "collected_cents": self.collected_cents,
            "unpaid_cents": self.unpaid_cents,
        }

    @property
    def unpaid_cents(self) -> int:
        """What the month charged and the month's money did not cover."""
        return self.value_cents - self.collected_cents


def party_months(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    party_id: str | None = None,
) -> tuple[PartyMonth, ...]:
    """Deposit charged per customer per month, the newest month first.

    Only issues count. A transfer moves a deposit between two parties without charging
    a new one, and counting it would show a customer growing on a day they only took
    over someone else's stock.
    """
    rows = connection.execute(
        f"""
        WITH charged AS (
            SELECT m.id AS movement_id,
                   substr(m.occurred_on, 1, 7) AS month,
                   m.to_party_id AS party_id,
                   m.quantity AS quantity,
                   COALESCE((
                       SELECT SUM(h.quantity_issued * h.rate_cents)
                       FROM deposit_holdings AS h
                       WHERE h.issue_movement_id = m.id
                   ), 0) AS value_cents
            FROM movements AS m
            WHERE {live_movement("m", ":until")}
              AND m.kind = 'issue'
              AND m.to_party_id IS NOT NULL
              AND m.occurred_on >= :since
              AND m.occurred_on <= :until
        )
        , paid AS (
            SELECT substr(s.occurred_on, 1, 7) AS month,
                   s.party_id AS party_id,
                   COALESCE(SUM(s.amount_cents), 0) AS collected_cents
            FROM settlements AS s
            WHERE {live_collected("s", ":until")}
              AND s.occurred_on >= :since
              AND s.occurred_on <= :until
            GROUP BY month, s.party_id
        )
        SELECT c.month, p.code, p.name, COUNT(*) AS issues,
               COALESCE(SUM(c.quantity), 0) AS quantity,
               COALESCE(SUM(c.value_cents), 0) AS value_cents,
               COALESCE(MAX(paid.collected_cents), 0) AS collected_cents
        FROM charged AS c
        JOIN parties AS p ON p.id = c.party_id
        LEFT JOIN paid ON paid.party_id = c.party_id AND paid.month = c.month
        WHERE :party_id IS NULL OR c.party_id = :party_id
        GROUP BY c.month, p.id
        ORDER BY c.month DESC, value_cents DESC, p.code
        """,
        {
            "since": to_iso_date(since),
            "until": to_iso_date(until),
            "party_id": party_id,
        },
    ).fetchall()
    return tuple(
        PartyMonth(
            month=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            issues=int(row[3]),
            quantity=int(row[4]),
            value_cents=int(row[5]),
            collected_cents=int(row[6]),
        )
        for row in rows
    )
