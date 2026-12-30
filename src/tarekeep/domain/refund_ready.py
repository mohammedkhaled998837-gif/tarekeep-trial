"""Customers whose stock is all back and whose money is still held.

This is the queue a counter clerk works through on a quiet afternoon: nothing of theirs is out,
the depot is holding their cash, and nobody has handed it back. The refundable figure is what
they are owed; the age is how long they have been owed it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import outstanding_as_of
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.settlement_queries import live_collected


@dataclass(frozen=True)
class RefundReady:
    """One customer owed money with nothing of theirs out."""

    party_code: str
    party_name: str
    held_cents: int
    last_moved_on: date | None

    def days_waiting(self, on: date) -> int | None:
        """How long since anything last moved on the account."""
        if self.last_moved_on is None:
            return None
        return (on - self.last_moved_on).days

    def payload(self, on: date) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "held_cents": self.held_cents,
            "last_moved_on": None if self.last_moved_on is None else self.last_moved_on.isoformat(),
            "days": self.days_waiting(on),
        }


def refund_ready(connection: sqlite3.Connection, *, on: date) -> tuple[RefundReady, ...]:
    """Every customer owed money with nothing out on the day, the largest balance first.

    The day decides all three questions: which money had been collected by then, which stock
    was still out then, and how long since anything last moved. Reading today's holdings
    against an older day would call a customer refund-ready in November for crates that only
    came back in December, and a clerk would hand back a deposit still carried by stock.
    """
    rows = connection.execute(
        f"""
        SELECT p.id, p.code, p.name,
               COALESCE(SUM(CASE WHEN {live_collected("s")} THEN s.amount_cents ELSE 0 END), 0)
               - COALESCE(SUM(CASE WHEN s.kind = 'refunded' THEN s.amount_cents ELSE 0 END), 0)
               AS held,
               (SELECT MAX(m.occurred_on) FROM movements AS m
                WHERE (m.from_party_id = p.id OR m.to_party_id = p.id)
                  AND {live_movement("m")}
                  AND m.occurred_on <= :on)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on <= :on
        GROUP BY p.id
        HAVING held > 0
        ORDER BY held DESC, p.code
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    out_of_stock: set[str] = set()
    for holding in outstanding_as_of(connection, on=on):
        if holding.quantity_outstanding > 0:
            out_of_stock.add(holding.party_id)
    return tuple(
        RefundReady(
            party_code=str(row[1]),
            party_name=str(row[2]),
            held_cents=int(row[3]),
            last_moved_on=None if row[4] is None else date.fromisoformat(str(row[4])),
        )
        for row in rows
        if str(row[0]) not in out_of_stock
    )
