"""Deposit prices that moved, and what the move cost or earned.

A deposit rate is a price. When it changes, the effect is not in the day's takings: the lots
issued before the change keep their old rate and the ones after carry the new one, so the
value on the books shifts by a number nobody wrote down. This reads the rate changes in a
period and the quantity issued either side of each one, so a price move can be explained.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.movement_records import live_movement


@dataclass(frozen=True)
class RateChange:
    """One change to a type's deposit, and what was issued at the new price after it."""

    type_code: str
    type_name: str
    effective_from: date
    previous_cents: int | None
    new_cents: int
    issued_after: int
    quantity_after: int

    @property
    def change_cents(self) -> int:
        """How much the price moved, in cents."""
        return 0 if self.previous_cents is None else self.new_cents - self.previous_cents

    def payload(self) -> dict[str, object]:
        """The row as the JSON surface shows it."""
        return {
            "type": self.type_code,
            "name": self.type_name,
            "effective_from": to_iso_date(self.effective_from),
            "previous_cents": self.previous_cents,
            "new_cents": self.new_cents,
            "change_cents": self.change_cents,
            "issued_after": self.issued_after,
            "quantity_after": self.quantity_after,
        }


def rate_changes(connection: sqlite3.Connection, *, since: date, until: date) -> list[RateChange]:
    """Every rate that took effect in the period, with what was issued at it."""
    rows = connection.execute(
        """
        SELECT t.code, t.name, r.effective_from, r.deposit_cents,
               (SELECT r2.deposit_cents FROM deposit_rates AS r2
                 WHERE r2.container_type_id = r.container_type_id
                   AND r2.effective_from < r.effective_from
                 ORDER BY r2.effective_from DESC LIMIT 1)
        FROM deposit_rates AS r
        JOIN container_types AS t ON t.id = r.container_type_id
        WHERE r.effective_from >= :since AND r.effective_from <= :until
        ORDER BY r.effective_from, t.code
        """,
        {"since": to_iso_date(since), "until": to_iso_date(until)},
    ).fetchall()
    out: list[RateChange] = []
    for row in rows:
        code = str(row[0])
        effective = parse_iso_date(str(row[2])[:10], field="effective_from")
        issued, quantity = connection.execute(
            f"""
            SELECT COUNT(DISTINCT m.id), COALESCE(SUM(h.quantity_issued), 0)
            FROM deposit_holdings AS h
            JOIN movements AS m ON m.id = h.issue_movement_id AND m.kind = 'issue'
            JOIN container_types AS t ON t.id = h.type_id
            WHERE t.code = :code AND h.issued_on >= :since AND m.occurred_on <= :until
              AND {live_movement("m", ":until")}
              AND NOT EXISTS (
                  SELECT 1 FROM deposit_rates AS later
                  WHERE later.container_type_id = t.id
                    AND later.effective_from > :since AND later.effective_from <= h.issued_on)
            """,
            {"code": code, "since": to_iso_date(effective), "until": to_iso_date(until)},
        ).fetchone()
        out.append(
            RateChange(
                type_code=code,
                type_name=str(row[1]),
                effective_from=effective,
                previous_cents=None if row[4] is None else int(row[4]),
                new_cents=int(row[3]),
                issued_after=int(issued),
                quantity_after=int(quantity),
            )
        )
    return out
