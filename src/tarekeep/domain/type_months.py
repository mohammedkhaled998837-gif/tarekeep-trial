"""What each container type earned in deposit, month by month.

The shelf report says what a type is worth today; the demand report says how many went
out. Neither says what the type actually charged, which is the figure a yard buys by. A
type whose issues hold up while its charge falls is a type being discounted quietly, and
the monthly line is the only place that shows before the year end does.

The charge is what the issues of the month opened: the deposit each holding was written
at, times the quantity, so a rate agreed with one customer shows up against the type it
was agreed for.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement


@dataclass(frozen=True)
class TypeMonth:
    """One type in one month, and what the month's issues charged."""

    month: str
    type_code: str
    type_name: str
    issues: int
    quantity: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "type": self.type_code,
            "name": self.type_name,
            "issues": self.issues,
            "quantity": self.quantity,
            "value_cents": self.value_cents,
        }


def type_months(
    connection: sqlite3.Connection, *, since: date, until: date, type_id: str | None = None
) -> tuple[TypeMonth, ...]:
    """Deposit charged per type per month, the newest month first.

    Only issues count: a transfer moves a deposit between two parties without charging a
    new one, and a count variance corrects a balance rather than selling anything.
    """
    rows = connection.execute(
        f"""
        WITH charged AS (
            SELECT m.id AS movement_id,
                   substr(m.occurred_on, 1, 7) AS month,
                   m.type_id AS type_id,
                   m.quantity AS quantity,
                   COALESCE((
                       SELECT SUM(h.quantity_issued * h.rate_cents)
                       FROM deposit_holdings AS h
                       WHERE h.issue_movement_id = m.id
                   ), 0) AS value_cents
            FROM movements AS m
            WHERE m.kind = 'issue' AND {live_movement("m", ":until")}
              AND m.to_party_id IS NOT NULL
              AND m.occurred_on >= :since
              AND m.occurred_on <= :until
        )
        SELECT c.month, t.code, t.name, COUNT(*) AS issues,
               COALESCE(SUM(c.quantity), 0) AS quantity,
               COALESCE(SUM(c.value_cents), 0) AS value_cents
        FROM charged AS c
        JOIN container_types AS t ON t.id = c.type_id
        WHERE :type_id IS NULL OR c.type_id = :type_id
        GROUP BY c.month, t.id
        ORDER BY c.month DESC, value_cents DESC, t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until), "type_id": type_id},
    ).fetchall()
    return tuple(
        TypeMonth(
            month=str(row[0]),
            type_code=str(row[1]),
            type_name=str(row[2]),
            issues=int(row[3]),
            quantity=int(row[4]),
            value_cents=int(row[5]),
        )
        for row in rows
    )
