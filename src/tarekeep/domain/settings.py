"""Operator settings: the few numbers a policy run needs, kept in the ledger.

Settings are typed where they are read, and a key this build does not know is
refused rather than stored and forgotten. Every change is signed.
"""

from __future__ import annotations

import sqlite3

from tarekeep.clock import Clock, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import InputError
from tarekeep.spec.enums import Capability
from tarekeep.spec.models import Actor

AGED_LOSS_DAYS = "aged_loss.days"
DEFAULTS: dict[str, str] = {AGED_LOSS_DAYS: "120"}


def read(connection: sqlite3.Connection, key: str) -> str:
    """The stored value for a key, or its default."""
    if key not in DEFAULTS:
        raise InputError(f"unknown setting {key!r}", code="setting.unknown", key=key)
    row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return DEFAULTS[key] if row is None else str(row[0])


def aged_loss_days(connection: sqlite3.Connection) -> int:
    """How long a holding may stay out before it is written off."""
    return int(read(connection, AGED_LOSS_DAYS))


def write(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    key: str,
    value: str,
) -> str:
    """Store a setting after checking it is one this build understands."""
    require_capability(actor, Capability.APPLY_AGED_LOSS)
    if key not in DEFAULTS:
        raise InputError(f"unknown setting {key!r}", code="setting.unknown", key=key)
    if key == AGED_LOSS_DAYS:
        _require_positive_days(value)
    previous = read(connection, key)
    connection.execute(
        """
        INSERT INTO settings (key, value, updated_at, updated_by) VALUES (?, ?, ?, ?)
        ON CONFLICT (key) DO UPDATE
        SET value = excluded.value, updated_at = excluded.updated_at,
            updated_by = excluded.updated_by
        """,
        (key, value, to_timestamp(clock.now()), actor.id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="setting.write",
        entity_type="setting",
        entity_id=key,
        before={"value": previous},
        after={"value": value},
    )
    return value


def _require_positive_days(value: str) -> None:
    try:
        days = int(value)
    except ValueError as error:
        raise InputError(
            "the write-off window must be a whole number of days",
            code="setting.invalid_value",
            key=AGED_LOSS_DAYS,
            value=value,
        ) from error
    if days < 1:
        raise InputError(
            "the write-off window must be at least one day",
            code="setting.invalid_value",
            key=AGED_LOSS_DAYS,
            value=value,
        )
