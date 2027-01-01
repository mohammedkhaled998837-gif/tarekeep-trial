"""Which clerk took which money.

Every receipt is signed by the actor who entered it, and a day's cash that does not match the till
is found by reading that signature. This groups the settlements of a period by the actor who
recorded them: how many receipts, what came in and what went back out, so a drawer that is short
has a name against it before the week is out.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected, live_refunded, live_settlement


@dataclass(frozen=True)
class ClerkTotals:
    """One actor's receipts over the period."""

    actor_name: str
    receipts: int
    collected_cents: int
    refunded_cents: int

    @property
    def net_cents(self) -> int:
        """What the actor took in less what they handed back."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "actor": self.actor_name,
            "receipts": self.receipts,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
        }


def settlement_clerks(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ClerkTotals, ...]:
    """Every actor who recorded money in the period, the most receipts first."""
    rows = connection.execute(
        f"""
        SELECT a.name, COUNT(CASE WHEN {live_settlement("s", ":until")} THEN 1 END),
               COALESCE(SUM(CASE WHEN {live_collected("s", ":until")}
                   THEN s.amount_cents ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {live_refunded("s", ":until")}
                   THEN s.amount_cents ELSE 0 END), 0)
        FROM settlements AS s
        JOIN actors AS a ON a.id = s.recorded_by
        WHERE s.occurred_on >= :since AND s.occurred_on <= :until
        GROUP BY a.id
        ORDER BY 2 DESC, a.name
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        ClerkTotals(
            actor_name=str(row[0]),
            receipts=int(row[1]),
            collected_cents=int(row[2]),
            refunded_cents=int(row[3]),
        )
        for row in rows
    )
