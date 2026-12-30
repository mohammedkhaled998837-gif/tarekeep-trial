"""One page for the week: what moved, what was paid, and what is waiting.

A depot closes its week on a Friday afternoon with five questions: how much went out and came
back, how much money moved, which statements went out, who did not collect, and what is
sitting too long. The reports answer each one separately; this reads them together so the
week is one page instead of five commands.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain import activity
from tarekeep.domain.late_returns import late_returns
from tarekeep.domain.reservation_queue import missed_pickups
from tarekeep.domain.settlement_queries import period_totals
from tarekeep.domain.statement_delivery import between, waiting


@dataclass(frozen=True)
class WeekClose:
    """A week of depot life, read as one page."""

    since: date
    until: date
    movements: int
    quantity: int
    collected_cents: int
    refunded_cents: int
    statements_delivered: int
    statements_waiting: int
    promises_missed: int
    lots_late: int

    @property
    def net_cents(self) -> int:
        """What the week added to the deposit cash."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The page as the JSON surface shows it."""
        return {
            "since": to_iso_date(self.since),
            "until": to_iso_date(self.until),
            "movements": self.movements,
            "quantity": self.quantity,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
            "statements_delivered": self.statements_delivered,
            "statements_waiting": self.statements_waiting,
            "promises_missed": self.promises_missed,
            "lots_late": self.lots_late,
        }


def week_close(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    late_days: int = 30,
) -> WeekClose:
    """Read the week between two days, and what it left waiting."""
    traffic = activity.activity(connection, since=since, until=until)
    cash = period_totals(connection, period_start=since, period_end=until)
    collected = sum(row[2] for row in cash)
    refunded = sum(row[3] for row in cash)
    return WeekClose(
        since=since,
        until=until,
        movements=traffic.movements,
        quantity=traffic.quantity,
        collected_cents=collected,
        refunded_cents=refunded,
        statements_delivered=len(between(connection, since=since, until=until)),
        statements_waiting=len(waiting(connection, today=until)),
        promises_missed=len(missed_pickups(connection, today=until)),
        lots_late=len(late_returns(connection, today=until, over_days=late_days)),
    )
