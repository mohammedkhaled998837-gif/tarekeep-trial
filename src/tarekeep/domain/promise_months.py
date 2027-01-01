"""How the promises went, month by month.

A promise is made for a pickup day. Read month by month, the pickups that were kept against
the ones that lapsed say whether the desk is over-promising or the customers are drifting,
and the two answers lead to different phone calls. The month is the pickup month, not the
month the promise was keyed: a promise for the first of May belongs to May whoever wrote it
down in March.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class PromiseMonth:
    """One pickup month: what was promised, and how it ended."""

    month: str
    promised: int
    kept: int
    by_hand: int
    lapsed: int
    cancelled: int
    still_open: int

    @property
    def kept_share(self) -> float:
        """The share of the month's closed promises that were kept."""
        closed = self.kept + self.lapsed + self.cancelled
        if closed == 0:
            return 0.0
        return self.kept / closed

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "month": self.month,
            "promised": self.promised,
            "kept": self.kept,
            "by_hand": self.by_hand,
            "lapsed": self.lapsed,
            "cancelled": self.cancelled,
            "still_open": self.still_open,
            "kept_share": round(self.kept_share, 4),
        }


def promise_months(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[PromiseMonth, ...]:
    """Promises grouped by the month of their pickup day, the newest month first."""
    rows = connection.execute(
        """
        SELECT substr(r.pickup_on, 1, 7) AS month,
               COUNT(*) AS promised,
               SUM(r.status='fulfilled' AND r.by_hand=0) AS kept,
               COALESCE(SUM(CASE WHEN r.status = 'expired' THEN 1 ELSE 0 END), 0) AS lapsed,
               COALESCE(SUM(CASE WHEN r.status = 'cancelled' THEN 1 ELSE 0 END), 0) AS cancelled,
               COALESCE(SUM(CASE WHEN r.status = 'open' THEN 1 ELSE 0 END), 0) AS still_open,
               SUM(r.by_hand)
        FROM reservations AS r
        WHERE r.pickup_on >= :since AND r.pickup_on <= :until
        GROUP BY month
        ORDER BY month DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        PromiseMonth(
            month=str(row[0]),
            promised=int(row[1]),
            by_hand=int(row[6]),
            kept=int(row[2]),
            lapsed=int(row[3]),
            cancelled=int(row[4]),
            still_open=int(row[5]),
        )
        for row in rows
    )
