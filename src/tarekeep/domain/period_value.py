"""What each closed period held when it was closed.

A closed period is a promise that its figures will not move. The close itself records who and
when; it does not record what the month came to. This reads each closed period with its
movements, its containers, its deposit money and its statements, so a year of closes can be
read down one column and the month that does not fit stands out.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.settlement_queries import live_collected, live_refunded


@dataclass(frozen=True)
class PeriodValue:
    """One closed period and what it came to."""

    period_start: date
    period_end: date
    closed_on: date
    closed_by: str
    movements: int
    quantity: int
    collected_cents: int
    refunded_cents: int
    statements: int
    reopened: bool

    @property
    def net_cents(self) -> int:
        """Deposit money the period added to the book."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "period_start": to_iso_date(self.period_start),
            "period_end": to_iso_date(self.period_end),
            "closed_on": to_iso_date(self.closed_on),
            "closed_by": self.closed_by,
            "movements": self.movements,
            "quantity": self.quantity,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
            "statements": self.statements,
            "reopened": self.reopened,
        }


def period_values(connection: sqlite3.Connection, *, limit: int = 24) -> list[PeriodValue]:
    """Every closed period, newest first, with what it came to."""
    rows = connection.execute(
        """
        SELECT c.period_start, c.period_end, c.closed_at, a.name, c.reopened_at
        FROM closed_periods AS c
        JOIN actors AS a ON a.id = c.closed_by
        ORDER BY c.period_start DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    out: list[PeriodValue] = []
    for row in rows:
        start = parse_iso_date(str(row[0])[:10], field="period_start")
        end = parse_iso_date(str(row[1])[:10], field="period_end")
        movements, quantity = connection.execute(
            f"""
            SELECT COUNT(*), COALESCE(SUM(quantity), 0) FROM movements
            WHERE occurred_on >= ?1 AND occurred_on <= ?2 AND {live_movement("movements", "?2")}
            """,
            (to_iso_date(start), to_iso_date(end)),
        ).fetchone()
        collected, refunded = connection.execute(
            f"""
            SELECT COALESCE(
                       SUM(CASE WHEN {live_collected("settlements", "?2")}
                           THEN amount_cents ELSE 0 END), 0),
                   COALESCE(
                       SUM(CASE WHEN {live_refunded("settlements", "?2")}
                           THEN amount_cents ELSE 0 END), 0)
            FROM settlements
            WHERE occurred_on >= ?1 AND occurred_on <= ?2
            """,
            (to_iso_date(start), to_iso_date(end)),
        ).fetchone()
        statements = int(
            connection.execute(
                """
                SELECT COUNT(*) FROM statements
                WHERE period_start >= ? AND period_end <= ?
                """,
                (to_iso_date(start), to_iso_date(end)),
            ).fetchone()[0]
        )
        out.append(
            PeriodValue(
                period_start=start,
                period_end=end,
                closed_on=parse_iso_date(str(row[2])[:10], field="closed_at"),
                closed_by=str(row[3]),
                movements=int(movements),
                quantity=int(quantity),
                collected_cents=int(collected),
                refunded_cents=int(refunded),
                statements=statements,
                reopened=row[4] is not None,
            )
        )
    return out
