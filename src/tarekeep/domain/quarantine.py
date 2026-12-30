"""Containers waiting for inspection.

A damaged container leaves the pool for quarantine and only comes back when
someone looks at it. Nothing in the ledger forces that look, so this report is
the reminder: what is sitting in quarantine, since when, and for how long. A keg
that has waited six weeks is either scrap or a release nobody recorded, and both
cost money.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date
from tarekeep.domain.rate_lookup import list_rates, rate_on
from tarekeep.spec.enums import ContainerState, MovementKind


def deposit_on(rates: dict[str, list[tuple[str, int]]], type_id: str, as_of: date) -> int:
    """What one container of this type carried on the day the report reads.

    The waiting stock is valued at the deposit in force on the day asked for, not at what
    the customer was charged when it went out: the page answers what the pool has parked
    in repair, and the answer has to be the same for a serial and for a pooled type, which
    carries no per-container price of its own.
    """
    return rate_on(rates.get(type_id), as_of)


@dataclass(frozen=True)
class QuarantinedContainer:
    """One container in quarantine, with how long it has been there."""

    container_id: str
    serial: str
    type_code: str
    since: date
    days_waiting: int
    value_cents: int


def waiting(connection: sqlite3.Connection, *, as_of: date) -> list[QuarantinedContainer]:
    """Containers in quarantine, oldest first, with the day they went in.

    The day is the movement that took the container out of service, so the age is
    measured from the damage rather than from whenever the row was written.
    """
    rows = connection.execute(
        """
        SELECT c.id AS container_id, c.serial, t.id AS type_id, t.code AS type_code,
               m.occurred_on AS since,
               CAST(julianday(:as_of) - julianday(m.occurred_on) AS INTEGER) AS days_waiting
        FROM containers AS c
        JOIN container_types AS t ON t.id = c.type_id
        JOIN movement_containers AS mc ON mc.container_id = c.id
        JOIN movements AS m ON m.id = mc.movement_id AND m.kind = :damage
        WHERE c.state = :state
          AND m.occurred_on <= :as_of
          AND m.occurred_on = (
              SELECT MAX(m2.occurred_on) FROM movement_containers AS mc2
              JOIN movements AS m2 ON m2.id = mc2.movement_id AND m2.kind = :damage
              WHERE mc2.container_id = c.id
          )
        ORDER BY m.occurred_on, c.serial
        """,
        {
            "as_of": to_iso_date(as_of),
            "damage": MovementKind.DAMAGE.value,
            "state": ContainerState.QUARANTINE.value,
        },
    ).fetchall()
    rates = list_rates(connection)
    return [
        QuarantinedContainer(
            container_id=str(row["container_id"]),
            serial=str(row["serial"]),
            type_code=str(row["type_code"]),
            since=date.fromisoformat(str(row["since"])),
            days_waiting=int(row["days_waiting"]),
            value_cents=deposit_on(rates, str(row["type_id"]), as_of),
        )
        for row in rows
    ]


@dataclass(frozen=True)
class PooledWaiting:
    """Damaged pooled stock of one type that nobody has released or scrapped yet."""

    type_id: str
    type_code: str
    quantity: int
    value_cents: int


def pooled_waiting(connection: sqlite3.Connection, *, as_of: date) -> list[PooledWaiting]:
    """Damaged less released less scrapped, per pooled type, oldest damage first.

    A pooled type has no per-container state to read, so what is waiting for
    inspection is the difference between the damage recorded and the two movements
    that take a damaged container out of quarantine.
    """
    rows = connection.execute(
        """
        SELECT t.id AS type_id, t.code AS type_code,
               COALESCE(SUM(CASE WHEN m.kind = 'damage' THEN m.quantity ELSE 0 END), 0)
             - COALESCE(SUM(CASE WHEN m.kind IN ('release', 'scrap') THEN m.quantity ELSE 0 END), 0)
                   AS quantity
        FROM container_types AS t
        JOIN movements AS m ON m.type_id = t.id
        WHERE t.tracking = 'pooled'
          AND m.kind IN ('damage', 'release', 'scrap')
        GROUP BY t.id, t.code
        HAVING COALESCE(SUM(CASE WHEN m.kind = 'damage' THEN m.quantity ELSE 0 END), 0)
             - COALESCE(SUM(CASE WHEN m.kind IN ('release', 'scrap') THEN m.quantity ELSE 0 END), 0)
             > 0
        ORDER BY t.code
        """
    ).fetchall()
    rates = list_rates(connection)
    return [
        PooledWaiting(
            type_id=str(row["type_id"]),
            type_code=str(row["type_code"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["quantity"]) * deposit_on(rates, str(row["type_id"]), as_of),
        )
        for row in rows
    ]
