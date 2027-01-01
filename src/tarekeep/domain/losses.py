"""Lost and scrapped units leave the pool. Only losses forfeit a deposit."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.movement_records import live_movement
from tarekeep.errors import InputError


@dataclass
class Totals:
    lost: int = 0
    damaged: int = 0
    scrapped: int = 0
    value_cents: int = 0
    entries: int = 0


def loss_reading(
    connection: sqlite3.Connection,
    *,
    since: date,
    until: date,
    party_id: str | None = None,
    type_id: str | None = None,
) -> list[sqlite3.Row]:
    """Read the whole window before grouping, so reversals cancel even across months.

    A recovery of an earlier period's loss is a deposit credit this period. It does
    not take another container out of the pool. The price split is the same one
    behind deposit_forfeitures, including the sign of the recovery.
    """
    return connection.execute(
        f"""
        WITH events AS (
            SELECT m.id,m.occurred_on,m.kind,m.from_party_id AS party_id,
                   m.type_id,m.quantity,m.id AS source
            FROM movements m
            WHERE m.kind IN ('loss','damage','scrap') AND {live_movement("m", ":until")}
              AND m.occurred_on BETWEEN :since AND :until
            UNION ALL
            SELECT r.id,r.occurred_on,'recovered',m.from_party_id,m.type_id,m.quantity,m.id
            FROM movements r JOIN movements m ON m.id=r.reverses_movement_id
            WHERE m.kind='loss' AND m.occurred_on<:since
              AND r.occurred_on BETWEEN :since AND :until
        )
        SELECT e.id,e.occurred_on,e.kind,substr(e.occurred_on,1,7) AS month,
               t.code AS type_code,t.name AS type_name,
               COALESCE(p.code,'-') AS party_code,COALESCE(p.name,'on site') AS party_name,
               COALESCE(c.quantity,e.quantity) AS units,COALESCE(h.rate_cents,0) AS rate,
               COALESCE(c.quantity*h.rate_cents,0) *
                   CASE WHEN e.kind='recovered' THEN -1 ELSE 1 END AS amount
        FROM events e JOIN container_types t ON t.id=e.type_id
        LEFT JOIN parties p ON p.id=e.party_id
        LEFT JOIN holding_consumptions c ON c.movement_id=e.source
            AND e.kind IN ('loss','recovered')
        LEFT JOIN deposit_holdings h ON h.id=c.holding_id
        WHERE (:party IS NULL OR e.party_id=:party) AND (:type IS NULL OR t.id=:type)
        ORDER BY e.occurred_on,t.code,e.id,c.holding_id
        """,
        {
            "party": party_id,
            "type": type_id,
            "since": since.isoformat(),
            "until": until.isoformat(),
        },
    ).fetchall()


def group_losses(rows: list[sqlite3.Row], *keys: str) -> dict[tuple[str, ...], Totals]:
    groups: dict[tuple[str, ...], Totals] = {}
    previous = None
    for row in rows:
        item = groups.setdefault(tuple(str(row[k]) for k in keys), Totals())
        if previous != row["id"]:
            item.entries += 1
            previous = row["id"]
        item.value_cents += row["amount"]
        if row["kind"] == "loss":
            item.lost += row["units"]
        elif row["kind"] == "damage":
            item.damaged += row["units"]
        elif row["kind"] == "scrap":
            item.scrapped += row["units"]
    return groups


@dataclass(frozen=True)
class LossRow:
    """Losses for one party and type over the period."""

    party_code: str
    party_name: str
    type_code: str
    quantity: int
    value_cents: int
    movements: int
    lost: int
    damaged: int
    scrapped: int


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
    data = loss_reading(
        connection,
        since=period_start,
        until=period_end,
        party_id=party_id,
        type_id=type_id,
    )
    groups = group_losses(data, "party_code", "party_name", "type_code")
    rows = [
        LossRow(
            code,
            name,
            typ,
            item.lost + item.scrapped,
            item.value_cents,
            item.entries,
            item.lost,
            item.damaged,
            item.scrapped,
        )
        for (code, name, typ), item in groups.items()
        if min_quantity is None or item.lost + item.scrapped >= min_quantity
    ]
    rows.sort(key=lambda row: (-row.quantity, -row.movements, row.party_code, row.type_code))
    return LossReport(period_start, period_end, tuple(rows))
