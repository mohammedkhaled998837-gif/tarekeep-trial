"""Compare issues and returns over the same days, by customer or container type."""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Literal

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import ISSUE_ENTRIES
from tarekeep.domain.movement_records import came_back

HUNDRED = 100


def per_hundred(issued: int, returned: int) -> float:
    """Containers back for every hundred issued."""
    return returned * HUNDRED / issued if issued else 0.0


def return_totals(
    connection: sqlite3.Connection, *, since: date, until: date, by: Literal["party", "type"]
) -> list[tuple[str, str, int, int]]:
    """Code, name, issues and returns, the weakest rate first."""
    table = "parties" if by == "party" else "container_types"
    rows = connection.execute(
        f"""
        SELECT subject.code, subject.name,
               COALESCE(SUM(m.issued), 0), COALESCE(SUM(m.returned), 0)
        FROM (
            SELECT party_id, type_id, quantity AS issued, 0 AS returned FROM ({ISSUE_ENTRIES})
            WHERE occurred_on >= :since AND occurred_on <= :until
            UNION ALL
            SELECT m.from_party_id, m.type_id, 0, m.quantity FROM movements AS m
            WHERE {came_back("m", ":until")}
              AND m.occurred_on >= :since AND m.occurred_on <= :until
        ) AS m
        JOIN {table} AS subject ON subject.id = m.{by}_id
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
