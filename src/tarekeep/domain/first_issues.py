"""When each customer first took stock out, and how long they have been trading.

Age of account is not the same as length of trade: some customers open an account and take
their first crates a year later. This reads each customer's first issue, so the desk can
see who is new to the yard whatever the ledger's registration date says.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.holding_queries import outstanding_as_of


@dataclass(frozen=True)
class FirstIssue:
    """One customer's first issue and what they hold now."""

    party_code: str
    party_name: str
    first_on: date
    quantity_out: int
    value_cents: int

    def days_trading(self, on: date) -> int:
        """How long the customer has been taking stock out."""
        return (on - self.first_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "first_on": self.first_on.isoformat(),
            "days_trading": self.days_trading(on),
            "quantity_out": self.quantity_out,
            "value_cents": self.value_cents,
        }


def first_issues(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[FirstIssue, ...]:
    """Every customer whose first issue fell in the period, the newest first.

    What the new customer was still holding is read at the end of the period: a period that
    opened in November is about November's book, not about the stock the customer has taken
    since, and a first issue read against today's holdings overstates every new account.
    """
    rows = connection.execute(
        """
        SELECT p.id, p.code, p.name, MIN(m.occurred_on)
        FROM movements AS m
        JOIN parties AS p ON p.id = m.to_party_id
        WHERE m.kind = 'issue' AND m.occurred_on <= :until
        GROUP BY p.id
        HAVING MIN(m.occurred_on) >= :since
        ORDER BY MIN(m.occurred_on) DESC, p.code
        """,
        {"since": since.isoformat(), "until": until.isoformat()},
    ).fetchall()
    held: dict[str, list[int]] = {}
    for holding in outstanding_as_of(connection, on=until):
        bucket = held.setdefault(holding.party_id, [0, 0])
        bucket[0] += holding.quantity_outstanding
        bucket[1] += holding.quantity_outstanding * holding.rate_cents
    return tuple(
        FirstIssue(
            party_code=str(row[1]),
            party_name=str(row[2]),
            first_on=date.fromisoformat(str(row[3])),
            quantity_out=held.get(str(row[0]), [0, 0])[0],
            value_cents=held.get(str(row[0]), [0, 0])[1],
        )
        for row in rows
    )
