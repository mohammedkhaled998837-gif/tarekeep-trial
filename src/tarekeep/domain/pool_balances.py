"""Pooled balances: quantities of a container type at each location.

A pooled type (crates, trays, pallets) is not tracked per serial number. What
the operator needs to know is how many are on site and how many each party
holds, so those counts live here, and every movement moves a quantity from one
place to the other in one transaction.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from tarekeep.errors import RuleViolation


def balance_at(connection: sqlite3.Connection, *, type_id: str, party_id: str | None) -> int:
    """How many of a pooled type sit at a location, zero when nothing recorded."""
    row = connection.execute(
        """
        SELECT quantity FROM pool_balances
        WHERE type_id = ? AND party_id IS ?
        """,
        (type_id, party_id),
    ).fetchone()
    return 0 if row is None else int(row[0])


def balances(connection: sqlite3.Connection, *, type_id: str) -> list[tuple[str | None, int]]:
    """Every non-empty location for a pooled type, largest holding first."""
    rows = connection.execute(
        """
        SELECT party_id, quantity FROM pool_balances
        WHERE type_id = ? AND quantity > 0
        ORDER BY quantity DESC, party_id
        """,
        (type_id,),
    ).fetchall()
    return [
        (None if row["party_id"] is None else str(row["party_id"]), int(row["quantity"]))
        for row in rows
    ]


def adjust(
    connection: sqlite3.Connection,
    *,
    type_id: str,
    party_id: str | None,
    delta: int,
) -> int:
    """Move a location's count by ``delta``, refusing to go below zero."""
    if delta == 0:
        raise RuleViolation("a movement must change a balance", code="movement.empty_quantity")
    row = connection.execute(
        "SELECT quantity FROM pool_balances WHERE type_id = ? AND party_id IS ?",
        (type_id, party_id),
    ).fetchone()
    current = 0 if row is None else int(row[0])
    updated = current + delta
    if updated < 0:
        raise RuleViolation(
            f"that location holds {current}, so it cannot give up {-delta}",
            code="pool.insufficient",
            type_id=type_id,
            party_id=party_id,
            available=current,
            requested=-delta,
        )
    if row is None:
        connection.execute(
            "INSERT INTO pool_balances (type_id, party_id, quantity) VALUES (?, ?, ?)",
            (type_id, party_id, updated),
        )
    else:
        connection.execute(
            "UPDATE pool_balances SET quantity = ? WHERE type_id = ? AND party_id IS ?",
            (updated, type_id, party_id),
        )
    return updated


def transfer_between(
    connection: sqlite3.Connection,
    *,
    type_id: str,
    from_party_id: str | None,
    to_party_id: str | None,
    quantity: int,
) -> None:
    """Move a quantity between two locations in one step."""
    if from_party_id == to_party_id:
        raise RuleViolation(
            "a movement needs two different locations",
            code="movement.same_location",
            party_id=from_party_id,
        )
    adjust(connection, type_id=type_id, party_id=from_party_id, delta=-quantity)
    adjust(connection, type_id=type_id, party_id=to_party_id, delta=quantity)


def total_on_site(connection: sqlite3.Connection, *, type_id: str) -> int:
    """How many of a pooled type the operator holds at its own sites."""
    return balance_at(connection, type_id=type_id, party_id=None)


def payload_for(connection: sqlite3.Connection, *, type_id: str) -> dict[str, Any]:
    """A location-to-quantity map for reports."""
    return {
        ("site" if party_id is None else party_id): quantity
        for party_id, quantity in balances(connection, type_id=type_id)
    }
