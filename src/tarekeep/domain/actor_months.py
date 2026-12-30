"""Who recorded what, month by month.

The quiet-actor report names the last thing each person signed. Read month by month, the same
record says whether the desk is spread across the team or resting on one pair of hands, and
which months nobody but one person touched the ledger. An auditor asks that question about a
month that has already been reported, so it is read from the signed record rather than from
who is logged in today.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.domain.months import recent_months


@dataclass(frozen=True)
class ActorMonth:
    """One actor in one month, and how many changes they signed."""

    month: str
    actor_name: str
    events: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"month": self.month, "actor": self.actor_name, "events": self.events}


@dataclass(frozen=True)
class MonthSigners:
    """What one month came to: how many changes, and how many people signed them."""

    month: str
    events: int
    signers: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"month": self.month, "events": self.events, "signers": self.signers}


def actor_months(
    connection: sqlite3.Connection, *, until: date, months: int
) -> tuple[ActorMonth, ...]:
    """Changes signed per actor per month, the newest month first, the busiest first."""
    found: list[ActorMonth] = []
    for label, start, end in recent_months(until, months=months):
        rows = connection.execute(
            """
            SELECT a.name, COUNT(*)
            FROM audit_events AS e
            JOIN actors AS a ON a.id = e.actor_id
            WHERE substr(e.at, 1, 10) >= :since AND substr(e.at, 1, 10) <= :until
            GROUP BY a.id
            ORDER BY COUNT(*) DESC, a.name
            """,
            {"since": start.isoformat(), "until": end.isoformat()},
        ).fetchall()
        found.extend(
            ActorMonth(month=label, actor_name=str(row[0]), events=int(row[1])) for row in rows
        )
    return tuple(found)


def month_signers(rows: tuple[ActorMonth, ...]) -> tuple[MonthSigners, ...]:
    """What each month came to, the newest month first."""
    totals: dict[str, tuple[int, int]] = {}
    for row in rows:
        events, signers = totals.get(row.month, (0, 0))
        totals[row.month] = (events + row.events, signers + 1)
    return tuple(
        MonthSigners(month=month, events=events, signers=signers)
        for month, (events, signers) in totals.items()
    )
