"""Who the deposit money came from and who it went back to.

The takings report splits a period by method and the daily cash reads it by day. Neither says
which customers the money actually moved for: the three who paid in most and the two who took
most back. This reads the settlements of a period per party and ranks them by what they moved,
so the money's traffic has names on it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_collected, live_refunded, live_settlement


@dataclass(frozen=True)
class FlowRow:
    """One party's deposit money over a period."""

    party_code: str
    party_name: str
    collected_cents: int
    refunded_cents: int
    receipts: int

    @property
    def net_cents(self) -> int:
        """What the party left on the book over the period."""
        return self.collected_cents - self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "collected_cents": self.collected_cents,
            "refunded_cents": self.refunded_cents,
            "net_cents": self.net_cents,
            "receipts": self.receipts,
        }


def cash_flow(
    connection: sqlite3.Connection, *, since: date, until: date, limit: int = 20
) -> list[FlowRow]:
    """The parties that moved the most deposit money in the period, biggest first."""
    rows = connection.execute(
        f"""
        SELECT p.code, p.name,
               COALESCE(SUM(CASE WHEN {live_collected("s", ":until")}
                   THEN s.amount_cents ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {live_refunded("s", ":until")}
                   THEN s.amount_cents ELSE 0 END), 0),
               COUNT(CASE WHEN {live_settlement("s", ":until")} THEN 1 END)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE s.occurred_on >= :since AND s.occurred_on <= :until
        GROUP BY p.id
        ORDER BY p.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        FlowRow(
            party_code=str(row[0]),
            party_name=str(row[1]),
            collected_cents=int(row[2]),
            refunded_cents=int(row[3]),
            receipts=int(row[4]),
        )
        for row in rows
    ]
    out.sort(
        key=lambda item: (
            -(item.collected_cents + item.refunded_cents),
            item.party_code,
        )
    )
    return out[:limit] if limit > 0 else out
