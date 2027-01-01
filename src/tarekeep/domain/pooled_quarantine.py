"""Replay the two destinations of pooled stock under inspection."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.errors import RuleViolation


@dataclass
class Inspection:
    waiting: int = 0
    yard_delta: int = 0
    minimum: int = 0
    shortage_day: str = ""


def inspection_stock(
    connection: sqlite3.Connection, *, on: date, through: date | None = None
) -> dict[str, Inspection]:
    """Read waiting stock and the yard effect. Reserve exits already booked after on."""
    results: dict[str, Inspection] = {}
    rows = connection.execute(
        """SELECT m.type_id,m.occurred_on,
                  SUM(CASE WHEN m.kind='damage' THEN m.quantity
                      ELSE COALESCE(l.from_yard,0)-m.quantity END) AS change,
                  SUM(CASE WHEN m.kind='release' THEN m.quantity
                      WHEN m.kind='damage' AND m.from_party_id IS NULL THEN -m.quantity
                      ELSE -COALESCE(l.from_yard,0) END) AS yard
           FROM movements m JOIN container_types t ON m.type_id=t.id
           LEFT JOIN legacy_scrap l ON l.movement_id=m.id
           WHERE t.tracking='pooled' AND m.kind IN ('damage','release','scrap')
             AND m.occurred_on<=?
           GROUP BY m.type_id,m.occurred_on ORDER BY m.type_id,m.occurred_on""",
        ((through or on).isoformat(),),
    )
    running: dict[str, int] = {}
    for type_id, day, change, yard in rows:
        item = results.setdefault(type_id, Inspection())
        balance = running.get(type_id, 0) + change
        running[type_id] = balance
        if day <= on.isoformat():
            item.waiting = balance
            item.yard_delta += yard
            item.minimum = balance
        else:
            item.minimum = min(item.minimum, balance)
        if balance < 0 and not item.shortage_day:
            item.shortage_day = day
    return results


def require_waiting(
    connection: sqlite3.Connection, *, type_id: str, code: str, on: date, quantity: int
) -> None:
    item = inspection_stock(connection, on=on, through=date.max).get(type_id, Inspection())
    if quantity > item.minimum:
        raise RuleViolation(
            f"{item.waiting} {code} waiting on {on}, {max(0, item.minimum)} available after "
            f"later exits. Record damaged yard stock with movements damage --type {code} "
            f"--quantity {quantity - max(0, item.minimum)} --on {on}",
            code="quarantine.insufficient",
            waiting=item.waiting,
        )
