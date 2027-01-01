"""Deposit money day by day, with the balance it left behind.

The month-end cash report answers "where did we end up". The counter asks a smaller
question every evening: what came in today, what went back out, and what does that leave
the drawer holding. This walks the settlements day by day and carries the balance forward,
so a gap between the drawer and the book shows up on the day it happened.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.settlement_queries import cash_held_as_of, live_settlement


@dataclass(frozen=True)
class CashDay:
    """One day of deposit money: in, out, and what the book holds after it."""

    on: date
    collected_cents: int
    refunded_cents: int
    balance_cents: int
    receipts: int
    forfeited_cents: int
    correction_cents: int

    @property
    def net_cents(self) -> int:
        """What the day added to or took from the deposit cash."""
        return (
            self.collected_cents
            - self.refunded_cents
            + self.correction_cents
            - self.forfeited_cents
        )

    def payload(self) -> dict[str, object]:
        """The day as the JSON surface shows it."""
        return {
            "on": to_iso_date(self.on),
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "forfeited_cents": self.forfeited_cents,
            "correction_cents": self.correction_cents,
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
    opening = (
        cash_held_as_of(connection, on=since - timedelta(days=1), party_id=party_id)
        if since > date.min
        else 0
    )
    rows = connection.execute(
        f"""
        WITH entries AS (
            SELECT s.occurred_on, s.party_id, s.kind, s.amount_cents,
                   {live_settlement("s", ":until")} AS live, 0 AS forfeited
            FROM settlements AS s
            UNION ALL
            SELECT occurred_on, party_id, NULL, 0, 0, amount_cents FROM deposit_forfeitures
        )
        SELECT occurred_on,
               SUM(CASE WHEN live AND kind = 'collected' THEN amount_cents ELSE 0 END),
               SUM(CASE WHEN live AND kind = 'refunded' THEN amount_cents ELSE 0 END),
               SUM(live), SUM(forfeited),
               SUM(CASE WHEN live THEN 0 WHEN kind = 'collected' THEN amount_cents
                        ELSE -amount_cents END)
        FROM entries
        WHERE occurred_on BETWEEN :since AND :until
          AND (:party_id IS NULL OR party_id = :party_id)
        GROUP BY occurred_on ORDER BY occurred_on
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until), "party_id": party_id},
    ).fetchall()
    running = opening
    days: list[CashDay] = []
    for row in rows:
        collected = int(row[1])
        refunded = int(row[2])
        running += collected - refunded + int(row[5]) - int(row[4])
        days.append(
            CashDay(
                on=parse_iso_date(str(row[0]), field="occurred_on"),
                collected_cents=collected,
                refunded_cents=refunded,
                balance_cents=running,
                receipts=int(row[3]),
                forfeited_cents=int(row[4]),
                correction_cents=int(row[5]),
            )
        )
    return CashWalk(since=since, until=until, opening_cents=opening, days=tuple(days))
