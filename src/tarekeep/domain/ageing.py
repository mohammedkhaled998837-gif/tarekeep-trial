"""Ageing: how long each outstanding deposit has been out.

The buckets are a reporting choice, so they live in one place and the SQL
returns the raw age in days; the same holding is then bucketed the same way in
every report that shows it.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import to_iso_date

BUCKETS: tuple[tuple[str, int | None], ...] = (
    ("0-30", 30),
    ("31-60", 60),
    ("61-90", 90),
    ("91-180", 180),
    ("180+", None),
)


@dataclass(frozen=True)
class AgeingRow:
    """Outstanding deposit for one party, type and age bucket."""

    party_id: str
    type_id: str
    bucket: str
    age_days: int
    quantity: int
    value_cents: int


def bucket_for(age_days: int) -> str:
    """The bucket an age in days belongs to, per :data:`BUCKETS`."""
    for label, ceiling in BUCKETS:
        if ceiling is None or age_days <= ceiling:
            return label
    return BUCKETS[-1][0]  # pragma: no cover - the last bucket has no ceiling


def rows(
    connection: sqlite3.Connection,
    *,
    as_of: date,
    party_id: str | None = None,
) -> list[AgeingRow]:
    """Outstanding holdings grouped by party, type and age in days.

    The quantity is what was still out on ``as_of``, not what is out now, so the
    same call answers today's question and last month's.
    """
    raw = connection.execute(
        """
        SELECT h.party_id, h.type_id,
               CAST(julianday(:as_of) - julianday(h.issued_on) AS INTEGER) AS age_days,
               SUM(h.quantity_issued - COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   JOIN movements AS m ON m.id = hc.movement_id
                   WHERE hc.holding_id = h.id AND m.occurred_on <= :as_of
               ), 0)) AS quantity,
               SUM((h.quantity_issued - COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   JOIN movements AS m ON m.id = hc.movement_id
                   WHERE hc.holding_id = h.id AND m.occurred_on <= :as_of
               ), 0)) * h.rate_cents) AS value_cents
        FROM deposit_holdings AS h
        WHERE (:party_id IS NULL OR h.party_id = :party_id)
          AND h.acquired_on <= :as_of
          AND h.quantity_issued - COALESCE((
              SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
              JOIN movements AS m ON m.id = hc.movement_id
              WHERE hc.holding_id = h.id AND m.occurred_on <= :as_of
          ), 0) > 0
        GROUP BY h.party_id, h.type_id, age_days
        ORDER BY h.party_id, h.type_id, age_days
        """,
        {"as_of": to_iso_date(as_of), "party_id": party_id},
    ).fetchall()
    return [
        AgeingRow(
            party_id=str(row["party_id"]),
            type_id=str(row["type_id"]),
            bucket=bucket_for(int(row["age_days"])),
            age_days=int(row["age_days"]),
            quantity=int(row["quantity"]),
            value_cents=int(row["value_cents"]),
        )
        for row in raw
    ]


def bucket_totals(rows_in: list[AgeingRow]) -> dict[str, int]:
    """Deposit value per bucket, with every bucket present even when empty."""
    totals = {label: 0 for label, _ in BUCKETS}
    for row in rows_in:
        totals[row.bucket] += row.value_cents
    return totals


def quantity_totals(rows_in: list[AgeingRow]) -> dict[str, int]:
    """Container count per bucket, with every bucket present even when empty."""
    totals = {label: 0 for label, _ in BUCKETS}
    for row in rows_in:
        totals[row.bucket] += row.quantity
    return totals


@dataclass(frozen=True)
class AgedGroup:
    """One party or type, with what it owes in each age bucket."""

    code: str
    name: str
    quantities: dict[str, int]
    values: dict[str, int]

    @property
    def quantity(self) -> int:
        """Containers outstanding in this group."""
        return sum(self.quantities.values())

    @property
    def value_cents(self) -> int:
        """Deposit value outstanding in this group."""
        return sum(self.values.values())


def by_party(connection: sqlite3.Connection, *, as_of: date) -> list[AgedGroup]:
    """Ageing per party: who is holding the oldest debt."""
    return _grouped(connection, as_of=as_of, group="party")


def by_type(connection: sqlite3.Connection, *, as_of: date) -> list[AgedGroup]:
    """Ageing per container type: which kind of stock stays out longest."""
    return _grouped(connection, as_of=as_of, group="type")


def _grouped(connection: sqlite3.Connection, *, as_of: date, group: str) -> list[AgedGroup]:
    """Bucket the open lots by one column, keeping every bucket present."""
    if group == "party":
        join = "JOIN parties AS g ON g.id = h.party_id"
        keys = "g.code AS code, g.name AS name"
        order = "g.code"
    else:
        join = "JOIN container_types AS g ON g.id = h.type_id"
        keys = "g.code AS code, g.name AS name"
        order = "g.code"
    raw = connection.execute(
        f"""
        SELECT {keys},
               CAST(julianday(:as_of) - julianday(h.issued_on) AS INTEGER) AS age_days,
               SUM(h.quantity_issued - COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   JOIN movements AS m ON m.id = hc.movement_id
                   WHERE hc.holding_id = h.id AND m.occurred_on <= :as_of
               ), 0)) AS quantity,
               SUM((h.quantity_issued - COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   JOIN movements AS m ON m.id = hc.movement_id
                   WHERE hc.holding_id = h.id AND m.occurred_on <= :as_of
               ), 0)) * h.rate_cents) AS value_cents
        FROM deposit_holdings AS h
        {join}
        WHERE h.acquired_on <= :as_of
        GROUP BY g.id, age_days
        ORDER BY {order}, age_days
        """,
        {"as_of": to_iso_date(as_of)},
    ).fetchall()
    groups: dict[str, AgedGroup] = {}
    for row in raw:
        if int(row["quantity"]) <= 0:
            continue
        code = str(row["code"])
        existing = groups.get(code)
        quantities = dict(existing.quantities) if existing else {label: 0 for label, _ in BUCKETS}
        values = dict(existing.values) if existing else {label: 0 for label, _ in BUCKETS}
        bucket = bucket_for(int(row["age_days"]))
        quantities[bucket] += int(row["quantity"])
        values[bucket] += int(row["value_cents"])
        groups[code] = AgedGroup(
            code=code,
            name=str(row["name"]),
            quantities=quantities,
            values=values,
        )
    return sorted(groups.values(), key=lambda item: (-item.value_cents, item.code))
