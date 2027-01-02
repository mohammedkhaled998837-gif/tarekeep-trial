"""Reading the deposit holdings: what is out, for how long, and what it is worth.

The writing side - opening a lot and consuming one - lives in
:mod:`tarekeep.domain.holdings`. These are the questions the reports ask of the same
rows, and they live apart so a report change cannot move a money write.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import parse_iso_date, to_iso_date
from tarekeep.domain.holding_types import Holding
from tarekeep.domain.movement_records import CORRECTION_OF
from tarekeep.domain.pooled_quarantine import inspection_stock
from tarekeep.spec.enums import Tracking


def open_holdings(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    type_id: str | None = None,
) -> list[Holding]:
    """Open lots for a party, oldest first: the order returns consume them."""
    clauses = ["party_id = :party_id", "quantity_outstanding > 0"]
    parameters: dict[str, Any] = {"party_id": party_id}
    if type_id is not None:
        clauses.append("type_id = :type_id")
        parameters["type_id"] = type_id
    sql = (
        "SELECT id, party_id, type_id, issue_movement_id, rate_cents, quantity_issued, "
        "quantity_outstanding, issued_on, acquired_on, closed_on FROM deposit_holdings WHERE "
        + " AND ".join(clauses)
        + " ORDER BY issued_on, id"
    )
    rows = connection.execute(sql, parameters).fetchall()
    return [_holding(row) for row in rows]


def outstanding_as_of(connection: sqlite3.Connection, *, on: date) -> list[Holding]:
    """Lots as they stood on a date, with what was still out of them then.

    ``quantity_outstanding`` is the position as recorded now, which is the right
    answer for today and the wrong one for last month: a return entered in December
    for a November docket leaves November's outstanding untouched. The quantity here
    is the lot's issue less the consumptions whose movement happened on or before the
    date, so a report about a past day reads the past.
    """
    rows = connection.execute(
        """
        SELECT h.id, h.party_id, h.type_id, h.issue_movement_id, h.rate_cents,
               h.quantity_issued, h.issued_on, h.acquired_on, h.closed_on,
               h.quantity_issued - COALESCE((
                   SELECT SUM(hc.quantity) FROM holding_consumptions AS hc
                   JOIN movements AS m ON m.id = hc.movement_id
                   WHERE hc.holding_id = h.id AND m.occurred_on <= :on
               ), 0) AS outstanding
        FROM deposit_holdings AS h
        WHERE h.acquired_on <= :on
        ORDER BY h.issued_on, h.id
        """,
        {"on": to_iso_date(on)},
    ).fetchall()
    return [
        Holding(
            id=str(row["id"]),
            party_id=str(row["party_id"]),
            type_id=str(row["type_id"]),
            issue_movement_id=str(row["issue_movement_id"]),
            rate_cents=int(row["rate_cents"]),
            quantity_issued=int(row["quantity_issued"]),
            quantity_outstanding=int(row["outstanding"]),
            issued_on=date.fromisoformat(str(row["issued_on"])),
            acquired_on=date.fromisoformat(str(row["acquired_on"] or row["issued_on"])),
            closed_on=None
            if row["closed_on"] is None or str(row["closed_on"]) > on.isoformat()
            else date.fromisoformat(str(row["closed_on"])),
        )
        for row in rows
        if int(row["outstanding"]) > 0
    ]


def outstanding_quantity(connection: sqlite3.Connection, *, party_id: str, type_id: str) -> int:
    """How many of one type a party still holds."""
    total = connection.execute(
        """
        SELECT COALESCE(SUM(quantity_outstanding), 0) FROM deposit_holdings
        WHERE party_id = ? AND type_id = ?
        """,
        (party_id, type_id),
    ).fetchone()[0]
    return int(total)


def exposure_cents(
    connection: sqlite3.Connection,
    *,
    party_id: str | None = None,
    type_id: str | None = None,
) -> int:
    """The deposit value still outstanding, optionally for one party or type."""
    clauses = ["quantity_outstanding > 0"]
    parameters: dict[str, Any] = {}
    if party_id is not None:
        clauses.append("party_id = :party_id")
        parameters["party_id"] = party_id
    if type_id is not None:
        clauses.append("type_id = :type_id")
        parameters["type_id"] = type_id
    sql = (
        "SELECT COALESCE(SUM(quantity_outstanding * rate_cents), 0) FROM deposit_holdings"
        + " WHERE "
        + " AND ".join(clauses)
    )
    total = connection.execute(sql, parameters).fetchone()[0]
    return int(total)


def _holding(row: sqlite3.Row) -> Holding:
    fields: dict[str, Any] = dict(row)
    closed = fields["closed_on"]
    return Holding(
        id=str(fields["id"]),
        party_id=str(fields["party_id"]),
        type_id=str(fields["type_id"]),
        issue_movement_id=str(fields["issue_movement_id"]),
        rate_cents=int(fields["rate_cents"]),
        quantity_issued=int(fields["quantity_issued"]),
        quantity_outstanding=int(fields["quantity_outstanding"]),
        issued_on=parse_iso_date(str(fields["issued_on"]), field="issued_on"),
        acquired_on=parse_iso_date(
            str(fields["acquired_on"] or fields["issued_on"]), field="acquired_on"
        ),
        closed_on=None if closed is None else parse_iso_date(str(closed), field="closed_on"),
    )


def liability_as_of(
    connection: sqlite3.Connection, *, on: date
) -> dict[tuple[str, str], tuple[int, int]]:
    """What was owed on a date, per party and type: quantity and deposit value.

    This is the question an auditor asks about a past day - "what did we owe on the
    thirtieth" - and it cannot be answered from the lots as they stand: a return
    entered later changes today's outstanding and must leave that day alone. The
    per-date quantities come from ``outstanding_as_of``, which is the one place that
    rule lives.
    """
    totals: dict[tuple[str, str], tuple[int, int]] = {}
    for lot in outstanding_as_of(connection, on=on):
        key = (lot.party_id, lot.type_id)
        quantity, value = totals.get(key, (0, 0))
        totals[key] = (
            quantity + lot.quantity_outstanding,
            value + lot.quantity_outstanding * lot.rate_cents,
        )
    return {key: pair for key, pair in totals.items() if pair[0] != 0}


def outstanding_by_type(
    connection: sqlite3.Connection, *, party_id: str | None = None
) -> dict[str, tuple[int, int]]:
    """Open quantity and deposit value per type, for one party or the whole book."""
    rows = connection.execute(
        """
        SELECT type_id,
               SUM(quantity_outstanding) AS quantity,
               SUM(quantity_outstanding * rate_cents) AS value_cents
        FROM deposit_holdings
        WHERE quantity_outstanding > 0
          AND (:party_id IS NULL OR party_id = :party_id)
        GROUP BY type_id
        """,
        {"party_id": party_id},
    ).fetchall()
    return {str(row["type_id"]): (int(row["quantity"]), int(row["value_cents"])) for row in rows}


def pool_on_site_as_of(connection: sqlite3.Connection, *, on: date) -> dict[str, int]:
    """The quantity of each pooled type standing in the depot on a date.

    ``pool_balances`` is where the stock stands now, which answers today and answers an older
    day wrongly: an issue entered in December leaves the depot then and not in November, and a
    turnover ratio drawn for November has to divide by November's shelf. This replays the
    movements up to the date instead, with the same arithmetic the audit checks against.
    """
    rows = connection.execute(
        """
        SELECT m.type_id AS type_id,
               SUM(CASE
                   WHEN m.kind IN ('intake', 'return') THEN m.quantity
                   WHEN m.kind = 'issue' AND EXISTS (
                       SELECT 1 FROM movements AS lost
                       WHERE lost.id = m.reverses_movement_id AND lost.kind = 'loss'
                   ) THEN 0
                   WHEN m.kind = 'issue' THEN -m.quantity
                   WHEN m.kind = 'adjust' THEN m.adjust_delta
                   ELSE 0
               END) AS quantity
        FROM movements AS m
        JOIN container_types AS t ON t.id = m.type_id
        WHERE m.occurred_on <= :on AND t.tracking = :pooled
        GROUP BY m.type_id
        """,
        {"on": to_iso_date(on), "pooled": Tracking.POOLED.value},
    ).fetchall()
    site = {str(row["type_id"]): int(row["quantity"]) for row in rows}
    for type_id, item in inspection_stock(connection, on=on).items():
        site[type_id] = site.get(type_id, 0) + item.yard_delta
    return site


# The last docket on the requested day determines both the state and the holder.
SERIAL_STATES = """
    SELECT c.id, c.serial, c.type_id, c.acquired_on, m.id AS movement_id,
           m.to_party_id AS holder_party_id,
           CASE
              WHEN m.kind IN ('issue', 'transfer') AND p.role = 'carrier' THEN 'in_transit'
              WHEN m.kind IN ('issue', 'transfer') THEN 'issued'
              WHEN m.kind = 'damage' THEN 'quarantine'
              WHEN m.kind = 'loss' THEN 'lost'
              WHEN m.kind = 'scrap' THEN 'scrapped'
              ELSE 'available'
           END AS state
    FROM containers AS c
    LEFT JOIN movements AS m ON m.id = (
        SELECT prior.id FROM movement_containers AS links
        JOIN movements AS prior ON prior.id = links.movement_id
        WHERE links.container_id = c.id AND prior.occurred_on <= :as_of
        ORDER BY prior.occurred_on DESC, prior.recorded_at DESC, prior.id DESC LIMIT 1
    )
    LEFT JOIN parties AS p ON p.id = m.to_party_id
    WHERE c.acquired_on <= :as_of OR m.id IS NOT NULL
"""


def state_counts_as_of(connection: sqlite3.Connection, *, on: date) -> dict[str, int]:
    """Count serials in each state at the close of a day."""
    return {
        str(row[0]): int(row[1])
        for row in connection.execute(
            f"SELECT state, COUNT(*) FROM ({SERIAL_STATES}) GROUP BY state",
            {"as_of": on.isoformat()},
        )
    }


def _entries(of: str) -> str:
    """A movement on its own day, and with the opposite sign on the day it was undone."""
    return (
        f"(SELECT m.id, m.reference, m.occurred_on, 1 AS sign FROM movements AS m WHERE {of}"
        " AND m.reverses_movement_id IS NULL"
        " UNION ALL SELECT m.id, m.reference, undone.occurred_on, -1 FROM movements AS m"
        f" JOIN movements AS undone ON undone.reverses_movement_id = m.id WHERE {of})"
    )


# What went out and what it charged, every correction on its own day with its own sign. A
# docket cancelled, replaced or taken down in a later month takes its charge back there, and
# the month it went out in keeps the figure it closed with, so the months always add up to
# what is on the book. ``issues`` counts dockets: putting one right leaves the count alone.
ISSUE_ENTRIES = f"""
    SELECT e.occurred_on AS occurred_on, h.party_id AS party_id, h.type_id AS type_id,
           e.sign * (COALESCE(e.reference, '') NOT LIKE '{CORRECTION_OF}%') AS issues,
           e.sign * h.quantity_issued AS quantity,
           e.sign * h.quantity_issued * h.rate_cents AS value_cents
    FROM {_entries("m.kind = 'issue'")} AS e
    JOIN deposit_holdings AS h ON h.issue_movement_id = e.id
    UNION ALL
    SELECT e.occurred_on, h.party_id, h.type_id, 0,
           -e.sign * c.quantity, -e.sign * c.quantity * h.rate_cents
    FROM {_entries(f"m.kind = 'return' AND m.reference LIKE '{CORRECTION_OF}%'")} AS e
    JOIN holding_consumptions AS c ON c.movement_id = e.id
    JOIN deposit_holdings AS h ON h.id = c.holding_id
"""
