"""How long after a statement the money behind it actually arrives.

The collection rate says how much of a period was collected, and the chase list says who owes now.
Neither says how long a customer takes once the statement is in their hands, which is the number a
depot uses to promise its own suppliers anything: a book that pays in nine days can be lent against
and a book that pays in forty cannot.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class PaymentLag:
    """One statement, and the first collection that followed it."""

    statement_id: str
    party_code: str
    party_name: str
    issued_on: date
    paid_on: date | None
    closing_cents: int

    @property
    def days(self) -> int | None:
        """Days from the statement to the money, or nothing when it has not come."""
        if self.paid_on is None:
            return None
        return (self.paid_on - self.issued_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "issued_on": self.issued_on.isoformat(),
            "paid_on": None if self.paid_on is None else self.paid_on.isoformat(),
            "closing_cents": self.closing_cents,
            "days": self.days,
        }


def payment_lags(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PaymentLag, ...]:
    """Statements issued in the period with the collection that answered them, slowest first."""
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, p.name, s.generated_at, s.closing_value_cents,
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
    out = [
        PaymentLag(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            issued_on=datetime.fromisoformat(str(row[3])).date(),
            closing_cents=int(row[4]),
            paid_on=None if row[5] is None else date.fromisoformat(str(row[5])),
        )
        for row in rows
    ]
    out.sort(
        key=lambda item: (
            item.days is None,
            -(item.days if item.days is not None else 0),
            item.party_code,
        )
    )
    return tuple(out)
