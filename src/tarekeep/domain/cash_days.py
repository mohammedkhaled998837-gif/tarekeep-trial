"""Deposit money day by day, with the balance it left behind.

The month-end cash report answers "where did we end up". The counter asks a smaller
question every evening: what came in today, what went back out, and what does that leave
the drawer holding. This walks the settlements day by day and carries the balance forward,
so a gap between the drawer and the book shows up on the day it happened.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.settlements import COLLECTED


@dataclass(frozen=True)
class CashDay:
    """One day of deposit money: in, out, and what the book holds after it."""

    on: date
    collected_cents: int
    refunded_cents: int
    balance_cents: int
    receipts: int

    @property
    def net_cents(self) -> int:
        """What the day added to or took from the deposit cash."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The day as the JSON surface shows it."""
        return {
            "on": to_iso_date(self.on),
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
            "balance_cents": self.balance_cents,
            "receipts": self.receipts,
        }


@dataclass(frozen=True)
class CashWalk:
    """The days read, and what was already on the book when they started."""

    since: date
    until: date
    opening_cents: int
    days: tuple[CashDay, ...]

    @property
    def closing_cents(self) -> int:
        """What the book holds at the end of the last day read."""
        return self.days[-1].balance_cents if self.days else self.opening_cents

    def payload(self) -> dict[str, object]:
        """The walk as the JSON surface shows it."""
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "opening_cents": self.opening_cents,
            "closing_cents": self.closing_cents,
            "days": [day.payload() for day in self.days],
        }


def cash_days(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    party_id: str | None = None,
) -> CashWalk:
    """Walk the settlements between two days, carrying the balance forward."""
    opening_clauses = ["occurred_on < :since"]
    parameters: dict[str, object] = {
        "since": to_iso_date(since),
        "until": to_iso_date(until),
        "party_id": party_id,
    }
    if party_id is not None:
        opening_clauses.append("party_id = :party_id")
        parameters["party_id"] = party_id
    opening = int(
        connection.execute(
            f"""
            SELECT COALESCE(SUM(CASE WHEN kind = 'collected' THEN amount_cents
                                     ELSE -amount_cents END), 0)
            FROM settlements
            WHERE {" AND ".join(opening_clauses)}
            """,
            parameters,
        ).fetchone()[0]
    )
    rows = connection.execute(
        """
        SELECT occurred_on,
               COALESCE(SUM(CASE WHEN kind = :collected THEN amount_cents ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN kind = :collected THEN 0 ELSE amount_cents END), 0),
               COUNT(*)
        FROM settlements
        WHERE occurred_on >= :since AND occurred_on <= :until
          AND (:party_id IS NULL OR party_id = :party_id)
        GROUP BY occurred_on
        ORDER BY occurred_on
        """,
        {**parameters, "collected": COLLECTED},
    ).fetchall()
    running = opening
    days: list[CashDay] = []
    for row in rows:
        collected = int(row[1])
        refunded = int(row[2])
        running += collected - refunded
        days.append(
            CashDay(
                on=parse_iso_date(str(row[0]), field="occurred_on"),
                collected_cents=collected,
                refunded_cents=refunded,
                balance_cents=running,
                receipts=int(row[3]),
            )
        )
    return CashWalk(since=since, until=until, opening_cents=opening, days=tuple(days))
