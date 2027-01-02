"""Which days of the week the yard actually works.

Staffing a depot from the monthly total is how a Saturday ends up with one loader and a
Tuesday with three. This reads the period's issues and returns by the weekday they landed
on, so the roster can follow the work instead of the calendar.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import came_back, live_movement

WEEK = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class DayLoad:
    """One weekday and what moved on it over the period."""

    weekday: str
    issues: int
    issued: int
    returns: int
    returned: int

    @property
    def movements(self) -> int:
        """How many movements landed on this weekday."""
        return self.issues + self.returns

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "weekday": self.weekday,
            "issues": self.issues,
            "issued": self.issued,
            "returns": self.returns,
            "returned": self.returned,
            "movements": self.movements,
        }


def weekday_load(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[DayLoad, ...]:
    """The period's issues and returns per weekday, busiest first."""
    rows = connection.execute(
        f"""
        SELECT CAST(strftime('%w', m.occurred_on) AS INTEGER) AS weekday,
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {came_back("m", ":until")} THEN 1 ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN {came_back("m", ":until")} THEN m.quantity ELSE 0 END), 0)
        FROM movements AS m
        WHERE m.kind IN ('issue', 'return') AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY weekday
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    by_index = {int(row[0]): row for row in rows}
    out: list[DayLoad] = []
    for index, name in enumerate(WEEK):
        # strftime counts Sunday as 0, so the list is read from Sunday to match it.
        row = by_index.get((index + 1) % 7)
        if row is None:
            continue
        out.append(
            DayLoad(
                weekday=name,
                issues=int(row[1]),
                issued=int(row[2]),
                returns=int(row[3]),
                returned=int(row[4]),
            )
        )
    out.sort(key=lambda item: (-item.movements, item.weekday))
    return tuple(out)
