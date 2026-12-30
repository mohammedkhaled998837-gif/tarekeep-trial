"""Deposit caps that changed, and by how much.

A cap decides whether the next issue is refused, so raising one is the moment a customer's
credit changes. Read on its own a cap looks arbitrary; read as a change it says who was
given more room and who was cut back, which is what a manager asks about a refusal.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date


@dataclass(frozen=True)
class CapEvent:
    """One change to a customer's deposit cap."""

    party_code: str
    party_name: str
    effective_from: date
    was_cents: int | None
    now_cents: int | None
    note: str | None

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "party": self.party_code,
            "name": self.party_name,
            "from": self.effective_from.isoformat(),
            "was_cents": self.was_cents,
            "now_cents": self.now_cents,
            "note": self.note,
        }


def cap_events(connection: sqlite3.Connection, *, since: date, until: date) -> tuple[CapEvent, ...]:
    """Every cap change that took effect in the period, newest first."""
    rows = connection.execute(
        """
        SELECT p.code, p.name, l.effective_from, l.limit_cents, l.note, l.id
        FROM party_deposit_limits AS l
        JOIN parties AS p ON p.id = l.party_id
        WHERE l.effective_from >= :since AND l.effective_from <= :until
        ORDER BY l.effective_from DESC, p.code, l.id
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out: list[CapEvent] = []
    for party_code, party_name, effective_from, limit_cents, note, limit_id in rows:
        previous = connection.execute(
            """
            SELECT limit_cents
            FROM party_deposit_limits
            WHERE party_id = (SELECT party_id FROM party_deposit_limits WHERE id = :id)
              AND effective_from < :from
            ORDER BY effective_from DESC, id DESC
            LIMIT 1
            """,
            {"id": str(limit_id), "from": str(effective_from)},
        ).fetchone()
        out.append(
            CapEvent(
                party_code=str(party_code),
                party_name=str(party_name),
                effective_from=date.fromisoformat(str(effective_from)),
                was_cents=None if previous is None else previous[0],
                now_cents=None if limit_cents is None else int(limit_cents),
                note=None if note is None else str(note),
            )
        )
    return tuple(out)
