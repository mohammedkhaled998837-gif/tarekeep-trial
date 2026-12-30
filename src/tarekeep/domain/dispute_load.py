"""Disputes still open, and how long a customer has been waiting on one.

A customer who says the statement is wrong is holding money the depot thinks is settled. The
dispute list shows them one at a time; what nobody reads is how long each has been open and
what the statements behind them are worth, which is the number that says whether the office is
answering claims or collecting them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date


@dataclass(frozen=True)
class OpenDispute:
    """One dispute still waiting for a decision."""

    dispute_id: str
    party_code: str
    party_name: str
    statement_id: str
    raised_on: date
    days_open: int
    closing_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "dispute": self.dispute_id,
            "party": self.party_code,
            "name": self.party_name,
            "statement_id": self.statement_id,
            "raised_on": to_iso_date(self.raised_on),
            "days_open": self.days_open,
            "closing_cents": self.closing_cents,
        }


def open_disputes(
    connection: sqlite3.Connection, *, today: date, over_days: int = 0
) -> list[OpenDispute]:
    """Every open dispute, the oldest first, with the money behind it."""
    rows = connection.execute(
        """
        SELECT d.id, p.code, p.name, d.statement_id, d.raised_on, s.closing_value_cents
        FROM statement_disputes AS d
        JOIN statements AS s ON s.id = d.statement_id
        JOIN parties AS p ON p.id = s.party_id
        WHERE d.status = 'open'
        ORDER BY d.raised_on, p.code
        """
    ).fetchall()
    out: list[OpenDispute] = []
    for row in rows:
        raised = parse_iso_date(str(row[4])[:10], field="raised_on")
        days = (today - raised).days
        if days < over_days:
            continue
        out.append(
            OpenDispute(
                dispute_id=str(row[0]),
                party_code=str(row[1]),
                party_name=str(row[2]),
                statement_id=str(row[3]),
                raised_on=raised,
                days_open=days,
                closing_cents=int(row[5]),
            )
        )
    return out
