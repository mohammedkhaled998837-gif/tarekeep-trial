"""The money still owed on statements already issued, by how long it has waited.

The payment speed report says who pays slowly; this says how much money is sitting in statements
nobody has paid, bucketed by age, so a month-end can answer "what are we owed and how old is it"
without adding the unpaid rows up by hand.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected

BUCKETS = (30, 60, 90)


@dataclass(frozen=True)
class OpenStatement:
    """One statement issued and not yet answered by a collection."""

    statement_id: str
    party_code: str
    party_name: str
    issued_on: date
    closing_cents: int
    days_open: int

    def bucket(self) -> str:
        """Which age band the statement falls in."""
        for edge in BUCKETS:
            if self.days_open <= edge:
                return f"up to {edge}"
        return f"over {BUCKETS[-1]}"

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "statement": self.statement_id,
            "party": self.party_code,
            "name": self.party_name,
            "issued_on": self.issued_on.isoformat(),
            "closing_cents": self.closing_cents,
            "days_open": self.days_open,
            "bucket": self.bucket(),
        }


def open_statements(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[OpenStatement, ...]:
    """Statements issued in the period with no collection behind them, the oldest first."""
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, p.name, s.generated_at, s.closing_value_cents
        FROM statements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.status = 'issued'
          AND date(s.generated_at) >= :since AND date(s.generated_at) <= :until
          AND NOT EXISTS (
              SELECT 1 FROM settlements AS t
              WHERE t.party_id = s.party_id AND {live_collected("t")}
                AND t.occurred_on >= date(s.generated_at)
          )
        ORDER BY date(s.generated_at), s.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        OpenStatement(
            statement_id=str(row[0]),
            party_code=str(row[1]),
            party_name=str(row[2]),
            issued_on=datetime.fromisoformat(str(row[3])).date(),
            closing_cents=int(row[4]),
            days_open=(until - datetime.fromisoformat(str(row[3])).date()).days,
        )
        for row in rows
    )
