"""Duplicate customers folded into one, and what moved with them.

A merge is the one operation that cannot be undone from the tool: the source's movements, money
and statements become the target's. This reads the period's merges with the code that
disappeared, so a customer asking where their history went has an answer.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class Merge:
    """One duplicate folded into a survivor."""

    source_code: str
    source_name: str
    target_code: str
    on: date
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "source": self.source_code,
            "source_name": self.source_name,
            "target": self.target_code,
            "on": self.on.isoformat(),
            "actor": self.actor_name,
        }


def _source(raw: str | None) -> tuple[str, str]:
    """The code and name of the customer a merge folded away."""
    if raw is None:
        return ("-", "-")
    try:
        loaded = json.loads(raw)
    except ValueError:
        return ("-", "-")
    if not isinstance(loaded, dict):
        return ("-", "-")
    source = loaded.get("source")
    if not isinstance(source, dict):
        return ("-", "-")
    return (str(source.get("code", "-")), str(source.get("name", "-")))


def merge_trail(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[Merge, ...]:
    """Every merge recorded in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT e.before_json, p.code, e.at, a.name
        FROM audit_events AS e
        JOIN parties AS p ON p.id = e.entity_id
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action = 'party.merge'
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out: list[Merge] = []
    for before, target_code, at, actor_name in rows:
        source_code, source_name = _source(before)
        out.append(
            Merge(
                source_code=source_code,
                source_name=source_name,
                target_code=str(target_code),
                on=datetime.fromisoformat(str(at)).date(),
                actor_name=str(actor_name),
            )
        )
    return tuple(out)
