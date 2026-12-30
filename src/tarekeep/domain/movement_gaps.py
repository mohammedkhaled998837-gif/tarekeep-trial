"""Days with nothing written down.

A quiet day and a day nobody entered are the same thing on the ledger, and the desk is the
only place that can tell them apart. This lists the days in a stretch with no movement at
all, so a week off can be seen as a week off and a missed docket can be chased.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class QuietDay:
    """One day in the stretch with no movement recorded."""

    on: date
    weekday: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {"on": self.on.isoformat(), "weekday": self.weekday}


@dataclass(frozen=True)
class GapReading:
    """The stretch read, and the days inside it nobody wrote anything on."""

    since: date
    until: date
    busy_days: int
    gaps: tuple[QuietDay, ...]

    @property
    def days(self) -> int:
        """How long the stretch is, both ends counted."""
        return (self.until - self.since).days + 1

    def payload(self) -> dict[str, object]:
        """The whole reading as the JSON surface shows it."""
        return {
            "since": self.since.isoformat(),
            "until": self.until.isoformat(),
            "days": self.days,
            "busy_days": self.busy_days,
            "quiet_days": len(self.gaps),
            "gaps": [gap.payload() for gap in self.gaps],
        }


def movement_gaps(connection: sqlite3.Connection, *, since: date, until: date) -> GapReading:
    """Every day in the stretch with no movement on it, the earliest first."""
    rows = connection.execute(
        """
        SELECT DISTINCT occurred_on
        FROM movements
        WHERE occurred_on >= :since AND occurred_on <= :until
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    busy = {date.fromisoformat(str(row[0])) for row in rows}
    gaps: list[QuietDay] = []
    day = since
    while day <= until:
        if day not in busy:
            gaps.append(QuietDay(on=day, weekday=day.strftime("%A")))
        day += timedelta(days=1)
    return GapReading(since=since, until=until, busy_days=len(busy), gaps=tuple(gaps))
