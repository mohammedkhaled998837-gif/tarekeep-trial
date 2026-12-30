"""Container types nobody has touched in a while.

A depot buys a hundred of something, the customer who asked for it stops ordering, and the
stack stays in the corner for a year. Nothing is broken and nothing is lost, so no report
mentions it: the pool counts it as available and the deposit report values it as stock. This
finds the types that have gone quiet, with how many are standing and what they are worth.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date

NEVER_MOVED = 10_000


@dataclass(frozen=True)
class QuietType:
    """One type with no movement for a stretch of days."""

    type_code: str
    type_name: str
    last_moved: date | None
    days_quiet: int
    on_hand: int
    out_with_parties: int
    value_cents: int

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "last_moved": None if self.last_moved is None else to_iso_date(self.last_moved),
            "days_quiet": self.days_quiet,
            "on_hand": self.on_hand,
            "out_with_parties": self.out_with_parties,
            "value_cents": self.value_cents,
        }


def quiet_types(
    connection: sqlite3.Connection, *, today: date, min_days: int = 90
) -> list[QuietType]:
    """Active types whose last movement is at least ``min_days`` behind us, quietest first."""
    rows = connection.execute(
        """
        SELECT t.code, t.name,
               (SELECT MAX(m.occurred_on) FROM movements AS m WHERE m.type_id = t.id) AS last_moved,
               (SELECT COUNT(*) FROM containers AS c
                 WHERE c.type_id = t.id AND c.state = 'available' AND c.retired_on IS NULL)
             + (SELECT COALESCE(SUM(b.quantity), 0) FROM pool_balances AS b
                 WHERE b.type_id = t.id AND b.party_id IS NULL),
               (SELECT COALESCE(SUM(h.quantity_outstanding), 0) FROM deposit_holdings AS h
                 WHERE h.type_id = t.id)
        FROM container_types AS t
        WHERE t.active = 1
        ORDER BY t.code
        """
    ).fetchall()
    rates: dict[str, int] = {}
    for code, rate in connection.execute(
        """
        SELECT t.code, r.deposit_cents
        FROM container_types AS t
        JOIN deposit_rates AS r ON r.container_type_id = t.id
        WHERE r.effective_from = (
            SELECT MAX(r2.effective_from) FROM deposit_rates AS r2
            WHERE r2.container_type_id = t.id
        )
        """
    ).fetchall():
        rates[str(code)] = int(rate)
    out: list[QuietType] = []
    for row in rows:
        code = str(row[0])
        last_moved = (
            None if row[2] is None else parse_iso_date(str(row[2])[:10], field="last_moved")
        )
        days_quiet = NEVER_MOVED if last_moved is None else (today - last_moved).days
        if days_quiet < min_days:
            continue
        on_hand = int(row[3])
        out_with = int(row[4])
        out.append(
            QuietType(
                type_code=code,
                type_name=str(row[1]),
                last_moved=last_moved,
                days_quiet=days_quiet,
                on_hand=on_hand,
                out_with_parties=out_with,
                value_cents=(on_hand + out_with) * rates.get(code, 0),
            )
        )
    out.sort(key=lambda item: (-item.on_hand, -item.days_quiet, item.type_code))
    return out
