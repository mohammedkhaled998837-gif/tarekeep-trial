"""How fast each customer pays once the statement is in their hands.

The settlement lag measures one statement at a time, which answers "is this one late" and not "who
pays well". A depot that wants to know whose statements it can rely on reads the same days grouped
by customer: the average wait, the slowest wait and how many statements are still open.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class PaymentSpeed:
    """One customer's payment record over the statements issued in a period."""

    party_code: str
    party_name: str
    statements: int
    paid: int
    slowest_days: int
    total_days: int

    @property
    def average_days(self) -> float:
        """The average wait on the statements that were paid."""
        return self.total_days / self.paid if self.paid else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "statements": self.statements,
            "paid": self.paid,
            "unpaid": self.statements - self.paid,
            "slowest_days": self.slowest_days,
            "average_days": round(self.average_days, 1),
        }


def party_payment_speeds(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PaymentSpeed, ...]:
    """Every customer issued a statement in the period, the slowest average first.

    A statement is paid when money the customer brought lands after it went out. A refund is
    the depot paying, and a receipt that was corrected never stayed with the depot, so neither
    settles a statement: counting them would report a customer as quick who has paid nothing.
    """
    rows = connection.execute(
        f"""
        SELECT p.code, p.name, s.id, s.generated_at,
               (
                   SELECT MIN(t.occurred_on) FROM settlements AS t
                   WHERE t.party_id = s.party_id AND {live_collected("t", ":until")}
                     AND t.occurred_on BETWEEN date(s.generated_at) AND :until
               ) AS paid_on
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.status = 'issued'
          AND date(s.generated_at) >= :since AND date(s.generated_at) <= :until
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    buckets: dict[tuple[str, str], list[int]] = {}
    for code, name, _statement, generated, paid_on in rows:
        bucket = buckets.setdefault((str(code), str(name)), [0, 0, 0, 0])
        bucket[0] += 1
        if paid_on is None:
            continue
        days = (date.fromisoformat(str(paid_on)) - date.fromisoformat(str(generated)[:10])).days
        bucket[1] += 1
        bucket[2] = max(bucket[2], days)
        bucket[3] += days
    out = [
        PaymentSpeed(
            party_code=code,
            party_name=name,
            statements=bucket[0],
            paid=bucket[1],
            slowest_days=bucket[2],
            total_days=bucket[3],
        )
        for (code, name), bucket in buckets.items()
    ]
    out.sort(key=lambda item: (-item.average_days, -item.slowest_days, item.party_code))
    return tuple(out)
