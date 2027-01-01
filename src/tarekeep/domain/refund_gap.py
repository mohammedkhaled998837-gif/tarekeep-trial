"""How long after the crates came back the deposit went back.

A return releases deposit, and the customer's money should follow it. When it does not, the
depot is holding cash it no longer has a claim on, and the customer has a reason to ring. This
reads each refund against the last return before it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.domain.settlement_queries import live_refunded


@dataclass(frozen=True)
class RefundGap:
    """One refund and the return it should have followed."""

    settlement_id: str
    party_code: str
    refunded_on: date
    amount_cents: int
    last_return_on: date | None

    @property
    def days(self) -> int | None:
        """Days between the last return and the refund, when there was one."""
        if self.last_return_on is None:
            return None
        return (self.refunded_on - self.last_return_on).days

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "settlement": self.settlement_id,
            "party": self.party_code,
            "refunded_on": self.refunded_on.isoformat(),
            "amount_cents": self.amount_cents,
            "last_return_on": None
            if self.last_return_on is None
            else self.last_return_on.isoformat(),
            "days": self.days,
        }


def refund_gaps(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[RefundGap, ...]:
    """Every refund in the period, the longest wait after a return first."""
    rows = connection.execute(
        f"""
        SELECT s.id, p.code, s.occurred_on, s.amount_cents,
               (SELECT MAX(m.occurred_on) FROM movements AS m
                WHERE m.kind = 'return' AND m.from_party_id = s.party_id
                   AND {live_movement("m", ":until")}
                  AND m.occurred_on <= s.occurred_on)
        FROM settlements AS s
        JOIN parties AS p ON p.id = s.party_id
        WHERE {live_refunded("s", ":until")}
          AND s.occurred_on >= :since AND s.occurred_on <= :until
        ORDER BY s.occurred_on DESC, s.id DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        RefundGap(
            settlement_id=str(row[0]),
            party_code=str(row[1]),
            refunded_on=date.fromisoformat(str(row[2])),
            amount_cents=int(row[3]),
            last_return_on=None if row[4] is None else date.fromisoformat(str(row[4])),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-(item.days or 0), item.party_code))
    return tuple(out)
