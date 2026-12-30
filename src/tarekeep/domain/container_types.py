"""Container types: the kinds of container the pool lends out.

A type carries the counting model (serial numbers or pooled quantities) and the
start of its deposit history. Rate changes live in
:mod:`tarekeep.domain.deposit_rates`.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.actors import clean_name
from tarekeep.domain.deposit_rates import insert_opening_rate, set_rate
from tarekeep.domain.parties import clean_code
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import CONTAINER_TYPE
from tarekeep.money import require_amount_range
from tarekeep.spec.enums import Capability, Tracking
from tarekeep.spec.models import Actor, ContainerType, DepositRate
from tarekeep.store.sequences import next_identifier


def create_type(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    code: str,
    name: str,
    tracking: Tracking,
    deposit_cents: int,
    effective_from: date,
) -> ContainerType:
    """Register a container type together with its opening deposit rate."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    cleaned_code = clean_code(code)
    cleaned_name = clean_name(name, field="container type name")
    require_amount_range(deposit_cents, field="deposit")
    type_id = next_identifier(connection, CONTAINER_TYPE)
    try:
        connection.execute(
            """
            INSERT INTO container_types (id, code, name, tracking, active, created_at, created_by)
            VALUES (?, ?, ?, ?, 1, ?, ?)
            """,
            (
                type_id,
                cleaned_code,
                cleaned_name,
                tracking.value,
                clock.now().isoformat(),
                actor.id,
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            f"a container type with code {cleaned_code} already exists",
            code="type.duplicate_code",
            code_value=cleaned_code,
        ) from exc
    created = ContainerType(
        id=type_id,
        code=cleaned_code,
        name=cleaned_name,
        tracking=tracking,
        active=True,
    )
    opening = insert_opening_rate(
        connection,
        clock,
        actor=actor,
        container_type=created,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="type.create",
        entity_type="container_type",
        entity_id=created.id,
        after={**created.payload(), "opening_rate": opening.payload()},
    )
    return created


MAX_NOTE_LENGTH = 300


def find_type(connection: sqlite3.Connection, reference: str) -> ContainerType | None:
    """Resolve a container type by identifier or by code, case-insensitively."""
    needle = reference.strip()
    row = connection.execute(
        """
        SELECT id, code, name, tracking, active, note FROM container_types
        WHERE id = ? OR upper(code) = upper(?)
        """,
        (needle, needle),
    ).fetchone()
    return None if row is None else _type(row)


def require_type(connection: sqlite3.Connection, reference: str) -> ContainerType:
    """Resolve a container type or refuse the request."""
    container_type = find_type(connection, reference)
    if container_type is None:
        raise NotFoundError(
            f"no container type matches {reference!r}",
            code="type.unknown",
            reference=reference,
        )
    return container_type


def require_active_type(connection: sqlite3.Connection, reference: str) -> ContainerType:
    """Resolve a container type that is still in service."""
    container_type = require_type(connection, reference)
    if not container_type.active:
        raise RuleViolation(
            f"container type {container_type.code} is retired",
            code="type.inactive",
            type=container_type.code,
        )
    return container_type


def list_types(
    connection: sqlite3.Connection, *, include_inactive: bool = False
) -> list[ContainerType]:
    """Container types ordered by code."""
    sql = "SELECT id, code, name, tracking, active, note FROM container_types"
    if not include_inactive:
        sql += " WHERE active = 1"
    rows = connection.execute(sql + " ORDER BY code").fetchall()
    return [_type(row) for row in rows]


def rename_type(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    name: str,
) -> ContainerType:
    """Change the display name of a type; the code stays as printed on dockets."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_type(connection, reference)
    cleaned = clean_name(name, field="container type name")
    connection.execute("UPDATE container_types SET name = ? WHERE id = ?", (cleaned, target.id))
    renamed = ContainerType(
        id=target.id,
        code=target.code,
        name=cleaned,
        tracking=target.tracking,
        active=target.active,
        note=target.note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="type.rename",
        entity_type="container_type",
        entity_id=target.id,
        before=target.payload(),
        after=renamed.payload(),
    )
    return renamed


def retire_type(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    active: bool,
) -> ContainerType:
    """Stop or resume issuing a type.

    A type with containers still in circulation cannot be retired: those
    containers would keep earning deposits against a type the operator claims
    is out of service.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_type(connection, reference)
    if not active:
        circulating = connection.execute(
            """
            SELECT count(*) FROM containers
            WHERE type_id = ? AND state NOT IN ('scrapped')
            """,
            (target.id,),
        ).fetchone()[0]
        out_with_parties = connection.execute(
            """
            SELECT COALESCE(SUM(quantity), 0) FROM pool_balances
            WHERE type_id = ? AND party_id IS NOT NULL
            """,
            (target.id,),
        ).fetchone()[0]
        promised = connection.execute(
            """
            SELECT count(*) FROM reservations
            WHERE type_id = ? AND status = 'open'
            """,
            (target.id,),
        ).fetchone()[0]
        if promised:
            raise RuleViolation(
                f"{target.code} has {int(promised)} promise(s) still standing, "
                "so it cannot be retired",
                code="type.still_promised",
                type=target.code,
                promises=int(promised),
            )
        if circulating or out_with_parties:
            raise RuleViolation(
                f"{target.code} still has {int(circulating) + int(out_with_parties)} "
                "container(s) in circulation",
                code="type.still_in_circulation",
                type=target.code,
                containers=int(circulating) + int(out_with_parties),
            )
    connection.execute(
        "UPDATE container_types SET active = ? WHERE id = ?", (1 if active else 0, target.id)
    )
    updated = ContainerType(
        id=target.id,
        code=target.code,
        name=target.name,
        tracking=target.tracking,
        active=active,
        note=target.note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="type.activate" if active else "type.retire",
        entity_type="container_type",
        entity_id=target.id,
        before=target.payload(),
        after=updated.payload(),
    )
    return updated


def change_rate(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    deposit_cents: int,
    effective_from: date,
    note: str | None = None,
) -> DepositRate:
    """Resolve a type by code or id and append a new deposit rate to its history.

    A retired type takes no new stock, so a price set on it prices nothing: every other door
    that writes against a type refuses one out of service, and the rate history has to hold
    the same line or a later revaluation prices crates nobody can hand out.
    """
    require_capability(actor, Capability.SET_DEPOSIT_RATE)
    container_type = require_active_type(connection, reference)
    return set_rate(
        connection,
        clock,
        actor=actor,
        container_type=container_type,
        deposit_cents=deposit_cents,
        effective_from=effective_from,
        note=note,
    )


def _type(row: sqlite3.Row) -> ContainerType:
    fields: dict[str, Any] = dict(row)
    note = fields.get("note")
    return ContainerType(
        id=str(fields["id"]),
        code=str(fields["code"]),
        name=str(fields["name"]),
        tracking=Tracking(str(fields["tracking"])),
        active=bool(fields["active"]),
        note=None if note is None else str(note),
    )


def set_type_note(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    note: str | None,
) -> ContainerType:
    """Write or clear the note on a type: the thing the code cannot say.

    An empty value clears it, the same way a cleared contact detail works on a party, so a
    note that stopped being true can be taken off instead of overwritten with a denial.
    """
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_type(connection, reference)
    cleaned = " ".join((note or "").split()) or None
    if cleaned is not None and len(cleaned) > MAX_NOTE_LENGTH:
        raise InputError(
            f"note must be at most {MAX_NOTE_LENGTH} characters",
            code="input.text_too_long",
            field="note",
            length=len(cleaned),
        )
    connection.execute("UPDATE container_types SET note = ? WHERE id = ?", (cleaned, target.id))
    updated = require_type(connection, target.id)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="type.note",
        entity_type="container_type",
        entity_id=target.id,
        before=target.payload(),
        after=updated.payload(),
    )
    return updated
