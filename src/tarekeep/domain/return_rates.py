"""Compare issues and returns over the same days, by customer or container type."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement

HUNDRED = 100

# A return travels in the opposite direction from an issue.
_PARTY = """
    JOIN parties AS subject ON subject.id =
        CASE WHEN m.kind = 'issue' THEN m.to_party_id ELSE m.from_party_id END
"""
_TYPE = "JOIN container_types AS subject ON subject.id = m.type_id"


def per_hundred(issued: int, returned: int) -> float:
    """Containers back for every hundred issued."""
    return returned * HUNDRED / issued if issued else 0.0


def return_totals(
    connection: sqlite3.Connection, *, since: date, until: date, by: Literal["party", "type"]
) -> list[tuple[str, str, int, int]]:
    """Code, name, issues and returns, the weakest rate first."""
    join = _PARTY if by == "party" else _TYPE
    rows = connection.execute(
        f"""
        SELECT subject.code, subject.name,
               COALESCE(SUM(CASE WHEN m.kind = 'issue' THEN m.quantity ELSE 0 END), 0),
               COALESCE(SUM(CASE WHEN m.kind = 'return' THEN m.quantity ELSE 0 END), 0)
        FROM movements AS m
        {join}
        WHERE m.kind IN ('issue', 'return') AND {live_movement("m", ":until")}
          AND m.occurred_on >= :since AND m.occurred_on <= :until
        GROUP BY subject.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    )
    totals = [
        (str(code), str(name), int(issued), int(returned))
        for code, name, issued, returned in rows
        if int(issued) > 0
    ]
    totals.sort(key=lambda row: (per_hundred(row[2], row[3]), -row[2], row[0]))
    return totals
