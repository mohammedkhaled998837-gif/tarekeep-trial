"""Contact details changed on customers in a period.

A phone number that changed is a statement that went to the wrong inbox and a reminder that
rang nobody. This reads the period's contact edits with what each field was before, so a
customer who says "I never got it" has an answer on the record.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date

FIELDS = ("phone", "email", "address")


@dataclass(frozen=True)
class ContactChange:
    """One change to one customer's contact details."""

    party_code: str
    on: date
    changed: tuple[str, ...]
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "on": self.on.isoformat(),
            "changed": list(self.changed),
            "actor": self.actor_name,
        }


def _fields(before: str | None, after: str | None) -> tuple[str, ...]:
    """Which details the edit actually touched."""

    def read(raw: str | None) -> dict[str, object]:
        if raw is None:
            return {}
        try:
            loaded = json.loads(raw)
        except ValueError:
            return {}
        return loaded if isinstance(loaded, dict) else {}

    old, new = read(before), read(after)
    return tuple(name for name in FIELDS if old.get(name) != new.get(name))


def contact_trail(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[ContactChange, ...]:
    """Every contact edit in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT p.code, e.at, e.before_json, e.after_json, a.name
        FROM audit_events AS e
        JOIN parties AS p ON p.id = e.entity_id
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action = 'party.contact'
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out: list[ContactChange] = []
    for party_code, at, before, after, actor_name in rows:
        changed = _fields(before, after)
        if not changed:
            continue
        out.append(
            ContactChange(
                party_code=str(party_code),
                on=datetime.fromisoformat(str(at)).date(),
                changed=changed,
                actor_name=str(actor_name),
            )
        )
    return tuple(out)
