"""Where each customer's paperwork stands, on one line.

Issued, handed over, and how long the last one has been waiting: three facts that live in
three places and are read one customer at a time. This puts them on one line per customer, so
the office can see who is up to date and who has been sitting on a statement for a month.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date


@dataclass(frozen=True)
class QueueRow:
    """One customer's paperwork state."""

    party_code: str
    party_name: str
    statements: int
    last_period_end: date | None
    delivered: bool
    days_waiting: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "statements": self.statements,
            "last_period_end": (
                None if self.last_period_end is None else to_iso_date(self.last_period_end)
            ),
            "delivered": self.delivered,
            "days_waiting": self.days_waiting,
        }


def statement_queue(connection: sqlite3.Connection, *, today: date) -> list[QueueRow]:
    """Every trading customer with its current statement and whether it went out."""
    rows = connection.execute(
        """
        SELECT p.code, p.name,
               (SELECT COUNT(*) FROM statements AS s WHERE s.party_id = p.id),
               (SELECT MAX(s.period_end) FROM statements AS s
                 WHERE s.party_id = p.id AND s.superseded_by IS NULL),
               (SELECT s.id FROM statements AS s
                 WHERE s.party_id = p.id AND s.superseded_by IS NULL
                 ORDER BY s.period_end DESC LIMIT 1),
               (SELECT s.generated_at FROM statements AS s
                 WHERE s.party_id = p.id AND s.superseded_by IS NULL
                 ORDER BY s.period_end DESC LIMIT 1)
        FROM parties AS p
        WHERE p.active = 1
          AND EXISTS (SELECT 1 FROM movements AS m
                      WHERE m.from_party_id = p.id OR m.to_party_id = p.id)
        ORDER BY p.code
        """
    ).fetchall()
    out: list[QueueRow] = []
    for row in rows:
        statement_id = None if row[4] is None else str(row[4])
        delivered = False
        if statement_id is not None:
            delivered = (
                connection.execute(
                    "SELECT 1 FROM statement_deliveries WHERE statement_id = ?",
                    (statement_id,),
                ).fetchone()
                is not None
            )
        days = 0
        if row[5] is not None:
            generated = parse_iso_date(str(row[5])[:10], field="generated_at")
            days = max(0, (today - generated).days)
        out.append(
            QueueRow(
                party_code=str(row[0]),
                party_name=str(row[1]),
                statements=int(row[2]),
                last_period_end=(
                    None if row[3] is None else parse_iso_date(str(row[3])[:10], field="period_end")
                ),
                delivered=delivered,
                days_waiting=0 if delivered else days,
            )
        )
    out.sort(key=lambda item: (-item.days_waiting, item.party_code))
    return out
