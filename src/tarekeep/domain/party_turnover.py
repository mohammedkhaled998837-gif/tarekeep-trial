"""Accounts switched on and off, and types retired.

The book changes shape outside the movements: a customer is deactivated, a type is retired,
and nothing moves on the day it happens. This reads those switches over a period, with who
made them, so the desk can see the book closing as well as trading.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date

SWITCHES = ("party.activate", "party.deactivate", "type.activate", "type.retire")


@dataclass(frozen=True)
class Turnover:
    """One switch recorded on the book."""

    action: str
    entity_id: str
    on: date
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "action": self.action,
            "entity": self.entity_id,
            "on": self.on.isoformat(),
            "actor": self.actor_name,
        }


def party_turnover(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[Turnover, ...]:
    """Every account or type switched in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT e.action, e.entity_id, e.at, a.name
        FROM audit_events AS e
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action IN ('party.activate', 'party.deactivate', 'type.activate',
                           'type.retire')
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        Turnover(
            action=str(row[0]),
            entity_id=str(row[1]),
            on=datetime.fromisoformat(str(row[2])).date(),
            actor_name=str(row[3]),
        )
        for row in rows
    )
