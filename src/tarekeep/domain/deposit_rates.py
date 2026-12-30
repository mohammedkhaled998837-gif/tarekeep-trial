"""Deposit price history for container types.

A type's deposit is a price over time, not a column: the rate in force on the
day a container left is the rate the operator owes back, so the history is
append-only and a past rate is never rewritten. A correction is a new rate
dated today, which the statement shows as its own line.

This module works on a resolved container type; resolving a code or identifier
belongs to :mod:`tarekeep.domain.container_types`.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import Clock, from_timestamp, parse_iso_date, to_iso_date
from tarekeep.domain import audit, periods
from tarekeep.errors import ConflictError, NotFoundError, RuleViolation
from tarekeep.identifiers import DEPOSIT_RATE
from tarekeep.money import require_amount_range
from tarekeep.spec.models import Actor, ContainerType, DepositRate
from tarekeep.store.sequences import next_identifier


def insert_opening_rate(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    container_type: ContainerType,
    deposit_cents: int,
    effective_from: date,
    note: str | None = None,
) -> DepositRate:
    """Record the first rate for a type that has no history yet."""
    existing = connection.execute(
        "SELECT count(*) FROM deposit_rates WHERE container_type_id = ?",
        (container_type.id,),
    ).fetchone()[0]
    if existing:
        raise RuleViolation(
            "this type already has a deposit rate history",
            code="rate.already_started",
            type=container_type.code,
        )
    return _insert(
        connection,
        clock,
        actor=actor,
        type_id=container_type.id,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
        type_code=container_type.code,
        note=note,
    )


def set_rate(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    container_type: ContainerType,
    deposit_cents: int,
    effective_from: date,
    note: str | None = None,
) -> DepositRate:
    """Append a new rate, dated after the latest one in force."""
    require_amount_range(deposit_cents, field="deposit")
    periods.require_open(connection, effective_from)
    latest = latest_rate(connection, container_type.id)
    if latest is not None and effective_from < latest.effective_from:
        raise RuleViolation(
            f"rate history is append-only; the latest rate starts "
            f"{to_iso_date(latest.effective_from)}",
            code="rate.not_append_only",
            type=container_type.code,
            latest_effective_from=to_iso_date(latest.effective_from),
        )
    rate = _insert(
        connection,
        clock,
        actor=actor,
        type_id=container_type.id,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
        type_code=container_type.code,
        note=note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="type.rate",
        entity_type="container_type",
        entity_id=container_type.id,
        before=None if latest is None else latest.payload(),
        after=rate.payload(),
    )
    return rate


def rates_for(connection: sqlite3.Connection, type_id: str) -> list[DepositRate]:
    """Every rate recorded for a type, oldest first."""
    rows = connection.execute(
        """
        SELECT id, container_type_id, deposit_cents, effective_from, recorded_at, note
        FROM deposit_rates WHERE container_type_id = ? ORDER BY effective_from
        """,
        (type_id,),
    ).fetchall()
    return [_rate(row) for row in rows]


def latest_rate(connection: sqlite3.Connection, type_id: str) -> DepositRate | None:
    """The most recently dated rate for a type, or ``None`` before the first."""
    row: sqlite3.Row | None = connection.execute(
        """
        SELECT id, container_type_id, deposit_cents, effective_from, recorded_at, note
        FROM deposit_rates WHERE container_type_id = ?
        ORDER BY effective_from DESC LIMIT 1
        """,
        (type_id,),
    ).fetchone()
    return None if row is None else _rate(row)


def rate_in_force(connection: sqlite3.Connection, type_id: str, on: date) -> DepositRate | None:
    """The rate that applies to a movement dated ``on``, if any."""
    row: sqlite3.Row | None = connection.execute(
        """
        SELECT id, container_type_id, deposit_cents, effective_from, recorded_at, note
        FROM deposit_rates
        WHERE container_type_id = ? AND effective_from <= ?
        ORDER BY effective_from DESC LIMIT 1
        """,
        (type_id, to_iso_date(on)),
    ).fetchone()
    return None if row is None else _rate(row)


def require_rate_in_force(connection: sqlite3.Connection, type_id: str, on: date) -> DepositRate:
    """The rate that applies on a date; a missing rate is a refusal, not a zero."""
    rate = rate_in_force(connection, type_id, on)
    if rate is None:
        raise NotFoundError(
            "no deposit rate is in force for that date",
            code="rate.missing",
            type_id=type_id,
            on=to_iso_date(on),
        )
    return rate


def _insert(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_id: str,
    deposit_cents: int,
    effective_from: date,
    type_code: str,
    note: str | None = None,
) -> DepositRate:
    require_amount_range(deposit_cents, field="deposit")
    rate_id = next_identifier(connection, DEPOSIT_RATE)
    try:
        connection.execute(
            """
            INSERT INTO deposit_rates
                (id, container_type_id, deposit_cents, effective_from, recorded_at,
                 recorded_by, note)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rate_id,
                type_id,
                deposit_cents,
                to_iso_date(effective_from),
                clock.now().isoformat(),
                actor.id,
                note,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            "a rate already exists for that date",
            code="rate.duplicate_date",
            type=type_code,
            effective_from=to_iso_date(effective_from),
        ) from exc
    return DepositRate(
        id=rate_id,
        container_type_id=type_id,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
        recorded_at=clock.now(),
    )


def _rate(row: sqlite3.Row) -> DepositRate:
    fields: dict[str, Any] = dict(row)
    return DepositRate(
        id=str(fields["id"]),
        container_type_id=str(fields["container_type_id"]),
        deposit_cents=int(fields["deposit_cents"]),
        effective_from=parse_iso_date(str(fields["effective_from"]), field="effective_from"),
        recorded_at=from_timestamp(str(fields["recorded_at"])),
        note=None if fields.get("note") is None else str(fields["note"]),
    )
