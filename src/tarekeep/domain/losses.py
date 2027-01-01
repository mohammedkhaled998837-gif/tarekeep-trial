"""Where containers are lost, and what that costs.

A pool leaks: a keg goes missing at a customer, a crate comes back broken, a
cylinder is scrapped. The write-off run charges the oldest lots in one sweep; this
report answers the other question, which is where the loss came from, because that
is the one an operator can act on.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.errors import InputError
from tarekeep.spec.enums import MovementKind
from tarekeep.store.sql import movement_value_cents

# A release puts an inspected container back into service, so it is not a loss;
# a scrap retires one, and it costs the deposit that was already charged.
LOSS_KINDS = (MovementKind.LOSS, MovementKind.DAMAGE, MovementKind.SCRAP)


@dataclass(frozen=True)
class LossRow:
    """Losses for one party and type over the period."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    value_cents: int
    movements: int


@dataclass(frozen=True)
class LossReport:
    """Losses over a period, grouped by party and type."""

    period_start: date
    period_end: date
    rows: tuple[LossRow, ...]

    @property
    def quantity(self) -> int:
        """Containers lost in the period."""
        return sum(row.quantity for row in self.rows)

    @property
    def value_cents(self) -> int:
        """Deposit value lost in the period."""
        return sum(row.value_cents for row in self.rows)


def losses(
    connection: sqlite3.Connection,
    *,
    period_start: date,
    period_end: date,
    party_id: str | None = None,
    type_id: str | None = None,
    min_quantity: int | None = None,
) -> LossReport:
    """Losses dated inside the period, valued at the rate each lot carried.

    The value is the deposit that was charged on the lot the loss consumed, not
    today's rate: a keg lost in January cost what a keg cost in January.
    """
    if period_end < period_start:
        raise InputError(
            "the period ends before it starts",
            code="report.period_out_of_order",
            since=to_iso_date(period_start),
            until=to_iso_date(period_end),
        )
    kinds = ", ".join(f"'{kind.value}'" for kind in LOSS_KINDS)
    value_sql = movement_value_cents("m")
    rows = connection.execute(
        f"""
        SELECT COALESCE(p.code, '-') AS party_code, COALESCE(p.name, 'on site') AS party_name,
               t.code AS type_code, SUM(m.quantity) AS quantity, COUNT(*) AS movements,
               SUM({value_sql}) AS value_cents
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        LEFT JOIN parties AS p ON p.id = COALESCE(m.from_party_id, m.to_party_id)
        WHERE {live_movement("m", ":end")}
          AND m.kind IN ({kinds})
          AND m.occurred_on BETWEEN :start AND :end
          AND (:party_id IS NULL OR m.from_party_id = :party_id OR m.to_party_id = :party_id)
          AND (:type_id IS NULL OR m.type_id = :type_id)
        GROUP BY party_code, party_name, t.code
        HAVING (:min_quantity IS NULL OR SUM(m.quantity) >= :min_quantity)
        ORDER BY SUM(m.quantity) DESC, party_code, t.code
        """,
        {
            "start": to_iso_date(period_start),
            "end": to_iso_date(period_end),
            "party_id": party_id,
            "type_id": type_id,
            "min_quantity": min_quantity,
        },
    ).fetchall()
    return LossReport(
        period_start=period_start,
        period_end=period_end,
        rows=tuple(
            LossRow(
                party_code=str(row["party_code"]),
                party_name=str(row["party_name"]),
                type_code=str(row["type_code"]),
                quantity=int(row["quantity"]),
                value_cents=int(row["value_cents"]),
                movements=int(row["movements"]),
            )
            for row in rows
        ),
    )
