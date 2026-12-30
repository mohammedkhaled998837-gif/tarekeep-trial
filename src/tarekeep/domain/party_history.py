"""What has been changed on a customer, in words a counter can read.

The audit table holds every change as the two JSON objects either side of it, which is right
for an auditor and useless at the counter. This turns those pairs into one line per change -
"phone 0100 -> 0111", "cap 500.00 -> 1000.00" - so a question about a number nobody
recognises is answered by reading five lines instead of a diff.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from tarekeep.domain.audit import trail
from tarekeep.money import format_cents

_FIELDS = (
    ("name", "name"),
    ("phone", "phone"),
    ("email", "email"),
    ("address", "address"),
    ("deposit_limit_cents", "cap"),
    ("tag", "tag"),
    ("count", "containers"),
    ("method", "method"),
    ("delivered_on", "delivered on"),
    ("first", "first serial"),
    ("last", "last serial"),
)


@dataclass(frozen=True)
class Change:
    """One line of a customer's history."""

    at: str
    actor: str
    action: str
    what: str

    def payload(self) -> dict[str, object]:
        """The change as the JSON surface shows it."""
        return {"at": self.at, "actor": self.actor, "action": self.action, "change": self.what}


def _render(field: str, value: object) -> str:
    if value is None or value == "":
        return "-"
    if field == "deposit_limit_cents":
        return format_cents(int(str(value)))
    return str(value)


def _one_line(before: dict[str, object] | None, after: dict[str, object] | None) -> str:
    """The fields that actually changed, before and after, as one line."""
    if after is None:
        return "removed"
    if before is None:
        parts = [
            f"{label} {_render(field, after[field])}"
            for field, label in _FIELDS
            if field in after and after[field] not in (None, "")
        ]
        return ", ".join(parts) or "recorded"
    parts = [
        f"{label} {_render(field, before.get(field))} -> {_render(field, after.get(field))}"
        for field, label in _FIELDS
        if field in after and before.get(field) != after.get(field)
    ]
    return ", ".join(parts) or "no visible change"


def history(connection: sqlite3.Connection, *, party_id: str, limit: int = 50) -> list[Change]:
    """Every signed change on one customer, newest first."""
    events = trail(connection, entity_type="party", entity_id=party_id, limit=limit)
    names = {
        str(row[0]): str(row[1])
        for row in connection.execute("SELECT id, name FROM actors").fetchall()
    }
    out = [
        Change(
            at=event.at.isoformat(),
            actor=names.get(event.actor_id, event.actor_id),
            action=event.action,
            what=_one_line(event.before, event.after),
        )
        for event in events
    ]
    out.sort(key=lambda item: item.at, reverse=True)
    return out
