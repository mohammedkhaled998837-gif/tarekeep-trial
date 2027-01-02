"""How many times the stock on the shelf went out and came back.

A type that sits on the shelf while another goes out three times is a type the depot bought
too many of. This reads the period's issues against what was standing on site at the end of
it, which is the closest a deposit ledger gets to a turnover figure.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.holding_queries import ISSUE_ENTRIES, pool_on_site_as_of
from tarekeep.store.sql import active_on


@dataclass(frozen=True)
class Turns:
    """One type's issues against what was standing."""

    type_code: str
    type_name: str
    issued: int
    on_site: int

    @property
    def turns(self) -> float:
        """How many times the standing stock went out over the period."""
        return self.issued / self.on_site if self.on_site else 0.0

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "issued": self.issued,
            "on_site": self.on_site,
            "turns": round(self.turns, 2),
        }


def stock_turns(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[Turns, ...]:
    """Every type with stock standing on the last day of the period, the most turns first.

    The denominator is the shelf on the day the period ends, not the shelf today: a period
    closed in November turns against November's stock, and dividing November's issues by
    December's shelf would flatter a type that has been emptying since.
    """
    rows = connection.execute(
        f"""
        SELECT t.id, t.code, t.name,
               COALESCE((SELECT SUM(quantity) FROM ({ISSUE_ENTRIES})
                         WHERE type_id = t.id
                           AND occurred_on >= :since AND occurred_on <= :until), 0),
               {active_on("t", ":until")}
        FROM container_types AS t
        ORDER BY t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    on_site = pool_on_site_as_of(connection, on=until)
    out = [
        Turns(
            type_code=str(row[1]),
            type_name=str(row[2]),
            issued=int(row[3]),
            on_site=on_site.get(str(row[0]), 0),
        )
        for row in rows
        # A type retired by then still counts for what it did or held in the period.
        if row[4] or row[3] or on_site.get(str(row[0]))
    ]
    out.sort(key=lambda item: (-item.turns, item.type_code))
    return tuple(out)
