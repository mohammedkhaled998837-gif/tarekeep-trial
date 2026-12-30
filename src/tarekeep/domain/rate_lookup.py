"""The list rate of a container type on a given day.

A rate is a history, not a number: the deposit on a type changes and every page that prices an old
movement has to ask which rate was in force that day. This is that question in one place, so the
letters and the reports answer it the same way.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import to_iso_date


def list_rates(connection: sqlite3.Connection) -> dict[str, list[tuple[str, int]]]:
    """Every type's deposit rate over time, keyed by type id and earliest first."""
    out: dict[str, list[tuple[str, int]]] = {}
    for type_id, effective, cents in connection.execute(
        """
        SELECT container_type_id, effective_from, deposit_cents
        FROM deposit_rates
        ORDER BY effective_from, recorded_at
        """
    ).fetchall():
        out.setdefault(str(type_id), []).append((str(effective), int(cents)))
    return out


def rate_on(history: list[tuple[str, int]] | None, on: date) -> int:
    """The rate that applied on a day, or nothing when none had started."""
    if not history:
        return 0
    found = 0
    for effective, cents in history:
        if effective > to_iso_date(on):
            break
        found = cents
    return found
