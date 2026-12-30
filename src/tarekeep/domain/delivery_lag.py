"""How long a statement sits between being written and reaching the customer.

The statement lag reads the wait from the period end to the day the page exists. This reads the
rest of the chain: the days between the page being generated and somebody handing it over, which
is where a statement that is right on the day it is written is argued with a month too late.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class DeliveryLag:
    """One statement, and how long it waited to go out."""

    statement_id: str
    party_code: str
    party_name: str
    method: str
    generated_on: date
    delivered_on: date

    @property
    def days(self) -> int:
        """Days between the page being written and the handover."""
        return (self.delivered_on - self.generated_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "method": self.method,
            "generated_on": self.generated_on.isoformat(),
            "delivered_on": self.delivered_on.isoformat(),
            "days": self.days,
        }


def delivery_lags(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DeliveryLag, ...]:
    """Statements handed over in the period, the longest wait first."""
    rows = connection.execute(
        """
        SELECT s.id, p.code, p.name, d.method, s.generated_at, d.delivered_on
        FROM statement_deliveries AS d
        JOIN statements AS s ON s.id = d.statement_id
        JOIN parties AS p ON p.id = s.party_id
        WHERE d.delivered_on >= :since AND d.delivered_on <= :until
        ORDER BY julianday(date(d.delivered_on)) - julianday(date(s.generated_at)) DESC, s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        DeliveryLag(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            method=str(row[3]),
            generated_on=datetime.fromisoformat(str(row[4])).date(),
            delivered_on=date.fromisoformat(str(row[5])),
        )
        for row in rows
    )
