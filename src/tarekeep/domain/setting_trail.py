"""Every change to an operator setting, and what it was before.

A setting decides what the ledger does next: how long a deposit may sit, which window a
write-off uses. Changing one is a policy change, and the record of what it used to be is the
only way to explain why last month's report reads the way it does.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class SettingChange:
    """One change to one operator setting."""

    key: str
    on: date
    was: str | None
    now: str | None
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "key": self.key,
            "on": self.on.isoformat(),
            "was": self.was,
            "now": self.now,
            "actor": self.actor_name,
        }


def _value(raw: str | None) -> str | None:
    """The value inside the recorded change, whatever shape the record has."""
    if raw is None:
        return None
    try:
        loaded = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(loaded, dict):
        found = loaded.get("value")
        return None if found is None else str(found)
    return None if loaded is None else str(loaded)


def setting_trail(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[SettingChange, ...]:
    """Every setting change in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT e.entity_id, e.at, e.before_json, e.after_json, a.name
        FROM audit_events AS e
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action = 'setting.write'
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        SettingChange(
            key=str(row[0]),
            on=datetime.fromisoformat(str(row[1])).date(),
            was=_value(row[2]),
            now=_value(row[3]),
            actor_name=str(row[4]),
        )
        for row in rows
    )
