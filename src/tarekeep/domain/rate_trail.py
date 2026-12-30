"""Agreed deposit rates changed on customers in a period.

A rate agreed with one customer is a promise about every future issue, so the day it changed is
the day the next statement's figures changed with it. This reads the period's agreements with
what the rate was before, which is what a customer querying an old statement is really asking.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class RateChange:
    """One agreed rate that was set or moved."""

    party_code: str
    on: date
    was_cents: int | None
    now_cents: int
    actor_name: str

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "on": self.on.isoformat(),
            "was_cents": self.was_cents,
            "now_cents": self.now_cents,
            "actor": self.actor_name,
        }


def _cents(raw: str | None) -> int | None:
    """The deposit inside a recorded rate change."""
    if raw is None:
        return None
    try:
        loaded = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(loaded, dict):
        return None
    found = loaded.get("deposit_cents")
    return None if found is None else int(found)


def rate_trail(
    connection: sqlite3.Connection, *, since: date, until: date
) -> tuple[RateChange, ...]:
    """Every agreed rate change in the period, the newest first."""
    rows = connection.execute(
        """
        SELECT p.code, e.at, e.before_json, e.after_json, a.name
        FROM audit_events AS e
        JOIN parties AS p ON p.id = e.entity_id
        JOIN actors AS a ON a.id = e.actor_id
        WHERE e.action = 'party.rate'
          AND date(e.at) >= :since AND date(e.at) <= :until
        ORDER BY e.at DESC, e.position DESC
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out: list[RateChange] = []
    for party_code, at, before, after, actor_name in rows:
        now = _cents(after)
        if now is None:
            continue
        out.append(
            RateChange(
                party_code=str(party_code),
                on=datetime.fromisoformat(str(at)).date(),
                was_cents=_cents(before),
                now_cents=now,
                actor_name=str(actor_name),
            )
        )
    return tuple(out)
