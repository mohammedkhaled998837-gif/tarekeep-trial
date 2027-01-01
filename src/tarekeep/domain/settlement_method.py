"""Deposit money read by the way it actually arrived.

A day's takings as one number hides how the money came in: cash at the counter, a cheque in the
post, a transfer that clears in two days. A depot that has stopped taking cash wants to know it
has, and a receipt with no method recorded is a hole in the daybook that only shows up when
somebody asks how a payment was made.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_settlement

NOT_RECORDED = "not recorded"


@dataclass(frozen=True)
class MethodTotal:
    """One way money moved, and what moved that way."""

    method: str
    collected_cents: int
    collected_count: int
    refunded_cents: int
    refunded_count: int

    @property
    def net_cents(self) -> int:
        """What the depot kept through this channel."""
        return self.collected_cents - self.refunded_cents

    @property
    def total_cents(self) -> int:
        """Money that moved either way."""
        return self.collected_cents + self.refunded_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "method": self.method,
            "collected_cents": self.collected_cents,
            "collected_count": self.collected_count,
            "refunded_cents": self.refunded_cents,
            "refunded_count": self.refunded_count,
            "net_cents": self.net_cents,
            "total_cents": self.total_cents,
        }


def settlements_by_method(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[MethodTotal, ...]:
    """Every method used in the period, the most money through it first."""
    rows = connection.execute(
        f"""
        SELECT COALESCE(method, :blank), kind, SUM(amount_cents), COUNT(*)
        FROM settlements
        WHERE occurred_on >= :since AND occurred_on <= :until
          AND {live_settlement("settlements", ":until")}
        GROUP BY COALESCE(method, :blank), kind
        """,
        {
            "blank": NOT_RECORDED,
            "since": to_iso_date(since),
            "until": to_iso_date(until),
        },
    ).fetchall()
    buckets: dict[str, dict[str, int]] = {}
    for method, kind, cents, count in rows:
        bucket = buckets.setdefault(str(method), {})
        bucket[f"{kind}_cents"] = int(cents)
        bucket[f"{kind}_count"] = int(count)
    out = [
        MethodTotal(
            method=method,
            collected_cents=bucket.get("collected_cents", 0),
            collected_count=bucket.get("collected_count", 0),
            refunded_cents=bucket.get("refunded_cents", 0),
            refunded_count=bucket.get("refunded_count", 0),
        )
        for method, bucket in buckets.items()
    ]
    out.sort(key=lambda item: (-item.total_cents, item.method))
    return tuple(out)
