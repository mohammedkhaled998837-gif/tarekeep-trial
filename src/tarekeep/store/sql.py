"""Query helpers that keep SQL honest.

Values are always bound parameters. An ``IN`` list travels as a single JSON
parameter read back through ``json_each``, so a list of any length stays one
prepared statement. Identifiers never come from user text: they are looked up
in a closed allowlist or the helper refuses.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any, Final

from tarekeep.errors import StoreError

_SORT_DIRECTIONS: Final = frozenset({"ASC", "DESC"})


def bind_list(values: Sequence[str]) -> str:
    """Encode a sequence as the JSON parameter an ``IN`` list reads."""
    return json.dumps(list(values), separators=(",", ":"))


def fetch_all(
    connection: sqlite3.Connection,
    sql: str,
    parameters: Mapping[str, Any] | Sequence[Any] | None = None,
) -> list[sqlite3.Row]:
    """Run a query and return every row."""
    return list(connection.execute(sql, parameters or ()).fetchall())


def fetch_one(
    connection: sqlite3.Connection,
    sql: str,
    parameters: Mapping[str, Any] | Sequence[Any] | None = None,
) -> sqlite3.Row | None:
    """Run a query and return its first row, or ``None``."""
    row: sqlite3.Row | None = connection.execute(sql, parameters or ()).fetchone()
    return row


def fetch_value(
    connection: sqlite3.Connection,
    sql: str,
    parameters: Mapping[str, Any] | Sequence[Any] | None = None,
) -> Any:
    """Run a single-value query and return the value, or ``None``."""
    row = fetch_one(connection, sql, parameters)
    return None if row is None else row[0]


def movement_value_cents(alias: str = "m") -> str:
    """SQL for what a movement's quantity was worth, in cents.

    A movement that consumed holdings is worth what those lots were issued at: a
    return, a loss or a write-off releases the deposit the party actually paid, and
    a rate that moved in between is a price for new stock, not a revaluation of
    stock a party already holds. A movement that consumes no lot - an issue, an
    adjustment - is worth the rate in force on its own day. The rule lives here
    because two reports read it, and a second copy of it is how they disagree.
    """
    return (
        "COALESCE("
        "(SELECT SUM(hc.quantity * h.rate_cents)"
        " FROM holding_consumptions AS hc"
        " JOIN deposit_holdings AS h ON h.id = hc.holding_id"
        f" WHERE hc.movement_id = {alias}.id),"
        f" {alias}.quantity * COALESCE(("
        "SELECT r.deposit_cents FROM deposit_rates AS r"
        f" WHERE r.container_type_id = {alias}.type_id"
        f" AND r.effective_from <= {alias}.occurred_on"
        " ORDER BY r.effective_from DESC LIMIT 1), 0))"
    )


def active_on(alias: str, day: str = ":on") -> str:
    """SQL for whether a party or a type was in use at the end of a day.

    The row only knows today. The audit trail knows each switch, so the first one after
    the day says what stood before it; with none after it, the row itself is the answer.
    """
    return (
        "COALESCE("
        "(SELECT json_extract(e.before_json, '$.active') FROM audit_events AS e"
        f" WHERE e.entity_type IN ('party', 'container_type') AND e.entity_id = {alias}.id"
        " AND e.action IN ('party.activate', 'party.deactivate', 'type.activate', 'type.retire')"
        f" AND substr(e.at, 1, 10) > {day}"
        f" ORDER BY e.position LIMIT 1), {alias}.active) = 1"
    )


def require_identifier(name: str, allowed: frozenset[str]) -> str:
    """Return ``name`` if it is in the closed allowlist, else refuse it."""
    if name not in allowed:
        raise StoreError(
            "identifier is not part of this query's allowlist",
            code="store.identifier_refused",
            identifier=name,
        )
    return name


def require_direction(value: str) -> str:
    """Return ``ASC`` or ``DESC``, refusing anything else."""
    upper = value.strip().upper()
    if upper not in _SORT_DIRECTIONS:
        raise StoreError(
            "sort direction must be ASC or DESC",
            code="store.direction_refused",
            value=value,
        )
    return upper
