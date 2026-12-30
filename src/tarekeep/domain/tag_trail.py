"""Labels put on and taken off customers in a period.

Labels are how the desk groups its customers, so the day a label changes is the day a grouped
report stops matching yesterday's. This reads the period's tagging with who did it, so a
disappearing row in a grouped report has an explanation.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class TagChange:
    """One label put on or taken off a customer."""

    party_code: str
    tag: str
    added: bool
    on: date
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "tag": self.tag,
            "change": "added" if self.added else "removed",
            "on": self.on.isoformat(),
            "actor": self.actor_name,
        }


def _tag(raw: str | None) -> str:
    """The label inside the recorded change."""
    if raw is None:
        return "-"
    try:
        loaded = json.loads(raw)
    except ValueError:
        return raw
    if isinstance(loaded, dict):
        return str(loaded.get("tag", "-"))
    return "-"


def tag_trail(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[TagChange, ...]:
    """Every label change in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT p.code, e.action, COALESCE(e.after_json, e.before_json), e.at, a.name
        FROM audit_events AS e
        JOIN parties AS p ON p.id = e.entity_id
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action IN ('party.tag', 'party.untag')
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    return tuple(
        TagChange(
            party_code=str(row[0]),
            tag=_tag(row[2]),
            added=str(row[1]) == "party.tag",
            on=datetime.fromisoformat(str(row[3])).date(),
            actor_name=str(row[4]),
        )
        for row in rows
    )
