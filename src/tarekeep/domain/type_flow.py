"""What each type took in, sent out and lost over a period.

The pool reports say where the stock stands today; this says how it got there. Read per type,
the four numbers explain a change in the balance without opening a single movement: how much
came back from customers, how much went out, and how much left for good.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class TypeFlow:
    """One type's movement over the period."""

    type_code: str
    type_name: str
    came_in: int
    went_out: int
    came_back: int
    left: int

    @property
    def net(self) -> int:
        """What the period added to what customers hold."""
        return self.went_out - self.came_back - self.left

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "came_in": self.came_in,
            "went_out": self.went_out,
            "came_back": self.came_back,
            "left": self.left,
            "net": self.net,
        }


def type_flow(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[TypeFlow, ...]:
    """Every type that moved in the period, the biggest net movement first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               COALESCE(SUM(CASE WHEN m.kind = 'intake' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'return' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind IN ('loss', 'damage', 'scrap')
                                 THEN m.quantity ELSE 0 END), 0)
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY t.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out = [
        TypeFlow(
            type_code=str(row[0]),
            type_name=str(row[1]),
            came_in=int(row[2]),
            went_out=int(row[3]),
            came_back=int(row[4]),
            left=int(row[5]),
        )
        for row in rows
    ]
    out.sort(key=lambda item: (-abs(item.net), item.type_code))
    return tuple(out)
