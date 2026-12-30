"""What a period's statements actually said, added up.

The statement list shows one customer's paperwork. The question an operator asks after a run
is bigger: what did the period's statements open at, issue, take back, write off, and close
at, across everybody. That total is what the deposit ledger has to agree with, and nothing
read it before.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class StatementTotals:
    """The money a period's statements carry, added up."""

    issued: int
    opening_cents: int
    charged_cents: int
    refunded_cents: int
    forfeited_cents: int
    closing_cents: int

    def payload(self) -> dict[str, object]:
        """The totals as the JSON surface shows it."""
        return {
            "statements": self.issued,
            "opening_cents": self.opening_cents,
            "charged_cents": self.charged_cents,
            "refunded_cents": self.refunded_cents,
            "forfeited_cents": self.forfeited_cents,
            "closing_cents": self.closing_cents,
        }


@dataclass(frozen=True)
class StatementValue:
    """One customer's statements in the period, and the period's total."""

    since: date
    until: date
    rows: tuple[tuple[str, str, int, int, int], ...]
    totals: StatementTotals

    def payload(self) -> dict[str, object]:
        """The reading as the JSON surface shows it."""
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "parties": [
                {
                    "party": code,
                    "name": name,
                    "statements": count,
                    "closing_cents": closing,
                    "forfeited_cents": forfeited,
                }
                for code, name, count, closing, forfeited in self.rows
            ],
            "totals": self.totals.payload(),
        }


def statement_value(connection: sqlite3.Connection, *, since: date, until: date) -> StatementValue:
    """Read the statements generated in a period, per customer and in total."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, COUNT(*) AS issued,
               COALESCE(SUM(s.closing_value_cents), 0),
               COALESCE(SUM(s.forfeited_value_cents), 0),
               COALESCE(SUM(s.opening_value_cents), 0),
               COALESCE(SUM(s.issued_value_cents), 0),
               COALESCE(SUM(s.refunded_value_cents), 0)
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE substr(s.generated_at, 1, 10) >= :since
          AND substr(s.generated_at, 1, 10) <= :until
        GROUP BY p.id
        ORDER BY p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return StatementValue(
        since=since,
        until=until,
        rows=tuple(
            (str(row[0]), str(row[1]), int(row[2]), int(row[3]), int(row[4])) for row in rows
        ),
        totals=StatementTotals(
            issued=sum(int(row[2]) for row in rows),
            opening_cents=sum(int(row[5]) for row in rows),
            charged_cents=sum(int(row[6]) for row in rows),
            refunded_cents=sum(int(row[7]) for row in rows),
            forfeited_cents=sum(int(row[4]) for row in rows),
            closing_cents=sum(int(row[3]) for row in rows),
        ),
    )
