"""Deposit money read by the way it arrived.

A month-end total answers "how much came in". It does not answer "how much of it was cash",
which is the number a drawer is counted against, and it does not separate a transfer that
cleared from a cheque still sitting in a wallet. This reads the settlements of a stretch of
days and splits them by method, with the receipts that named no method kept apart rather
than folded into cash.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.settlement_queries import live_settlement
from tarekeep.domain.settlements import COLLECTED, PAYMENT_METHODS

UNRECORDED = "unrecorded"


@dataclass(frozen=True)
class MethodTotal:
    """One way the money moved, over the days read."""

    method: str
    collected_cents: int
    refunded_cents: int
    count: int

    @property
    def net_cents(self) -> int:
        """What the method left behind: what came in less what went back."""
        return self.collected_cents - self.refunded_cents


@dataclass(frozen=True)
class Takings:
    """Every method that moved money in the stretch, in the order it is read."""

    since: date
    until: date
    rows: tuple[MethodTotal, ...]

    @property
    def net_cents(self) -> int:
        """Everything that moved, net."""
        return sum(row.net_cents for row in self.rows)


def takings_by_method(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    party_id: str | None = None,
    tag: str | None = None,
) -> Takings:
    """Read the settlements between two days, one row per method."""
    clauses = [
        "occurred_on >= :since",
        "occurred_on <= :until",
        live_settlement("settlements", ":until"),
    ]
    parameters: dict[str, object] = {"since": to_iso_date(since), "until": to_iso_date(until)}
    if party_id is not None:
        clauses.append("party_id = :party_id")
        parameters["party_id"] = party_id
    if tag is not None and tag.strip():
        clauses.append("party_id IN (SELECT party_id FROM party_tags WHERE tag = :tag)")
        parameters["tag"] = " ".join(tag.split()).lower()
    rows = connection.execute(
        f"""
        SELECT COALESCE(method, '{UNRECORDED}') AS moved_by,
               kind,
               COALESCE(SUM(amount_cents), 0) AS total,
               COUNT(*) AS receipts
        FROM settlements
        WHERE {" AND ".join(clauses)}
        GROUP BY moved_by, kind
        """,
        parameters,
    ).fetchall()
    totals: dict[str, dict[str, int]] = {}
    for row in rows:
        method = str(row[0])
        bucket = totals.setdefault(method, {"collected": 0, "refunded": 0, "count": 0})
        if str(row[1]) == COLLECTED:
            bucket["collected"] += int(row[2])
        else:
            bucket["refunded"] += int(row[2])
        bucket["count"] += int(row[3])
    order = {name: position for position, name in enumerate((*PAYMENT_METHODS, UNRECORDED))}
    return Takings(
        since=since,
        until=until,
        rows=tuple(
            MethodTotal(
                method=method,
                collected_cents=bucket["collected"],
                refunded_cents=bucket["refunded"],
                count=bucket["count"],
            )
            for method, bucket in sorted(
                totals.items(), key=lambda item: order.get(item[0], len(order))
            )
        ),
    )
