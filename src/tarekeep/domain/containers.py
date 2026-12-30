"""Containers: the serialised population of the pool.

A serial-tracked container is registered once, then moves through the states in
:mod:`tarekeep.domain.transitions`. Pooled types have no rows here: their
population is a count per location, which lives with the movements that change
it.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

from tarekeep.clock import Clock, parse_iso_date, to_iso_date
from tarekeep.domain import audit
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.transitions import is_terminal
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import CONTAINER
from tarekeep.spec.enums import Capability, ContainerState, MovementKind, Tracking
from tarekeep.spec.models import Actor, Container
from tarekeep.store.sequences import next_identifier

SERIAL_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9-]{1,31}$")


MAX_NOTE_LENGTH = 240


def clean_note(raw: str | None) -> str | None:
    """Trim a note about a container, and refuse one longer than a line can hold."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_NOTE_LENGTH:
        raise InputError(
            f"note must be at most {MAX_NOTE_LENGTH} characters",
            code="input.text_too_long",
            field="note",
        )
    return cleaned


def set_note(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    note: str | None,
) -> Container:
    """Change what the yard knows about one container; an empty note clears it."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_container(connection, reference)
    cleaned = clean_note(note)
    if cleaned == target.note:
        return target
    connection.execute("UPDATE containers SET note = ? WHERE id = ?", (cleaned, target.id))
    updated = require_container(connection, target.id or "")
    audit.record(
        connection,
        clock,
        actor=actor,
        action="container.note",
        entity_type="container",
        entity_id=target.id or "",
        before={"note": target.note},
        after={"note": updated.note},
    )
    return updated


def clean_serial(raw: str) -> str:
    """Normalise a serial number and refuse anything unreadable."""
    serial = raw.strip().upper()
    if not SERIAL_PATTERN.match(serial):
        raise InputError(
            "serial must be 2-32 characters: letters, digits or hyphens",
            code="input.invalid_serial",
            field="serial",
            value=raw,
        )
    return serial


def register(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    serial: str,
    type_reference: str,
    acquired_on: date,
    note: str | None = None,
) -> Container:
    """Add one container to the pool, available at the operator's site."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    cleaned = clean_serial(serial)
    container_type = require_type(connection, type_reference)
    if container_type.tracking is not Tracking.SERIAL:
        raise RuleViolation(
            f"type {container_type.code} is counted in pools, not by serial",
            code="container.pooled_type",
            type=container_type.code,
        )
    if not container_type.active:
        raise RuleViolation(
            f"container type {container_type.code} is retired",
            code="type.inactive",
            type=container_type.code,
        )
    if acquired_on > clock.now().date():
        raise RuleViolation(
            f"{cleaned} cannot be acquired on {acquired_on.isoformat()}, which has not happened",
            code="container.acquired_in_future",
            serial=cleaned,
            acquired_on=acquired_on.isoformat(),
        )
    container_id = next_identifier(connection, CONTAINER)
    try:
        connection.execute(
            """
            INSERT INTO containers
                (id, serial, type_id, state, holder_party_id, acquired_on, retired_on,
                 created_at, created_by, note)
            VALUES (?, ?, ?, ?, NULL, ?, NULL, ?, ?, ?)
            """,
            (
                container_id,
                cleaned,
                container_type.id,
                ContainerState.AVAILABLE.value,
                to_iso_date(acquired_on),
                clock.now().isoformat(),
                actor.id,
                clean_note(note),
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            f"a container with serial {cleaned} is already registered",
            code="container.duplicate_serial",
            serial=cleaned,
        ) from exc
    registered = Container(
        id=container_id,
        serial=cleaned,
        type_id=container_type.id,
        state=ContainerState.AVAILABLE,
        holder_party_id=None,
        acquired_on=acquired_on,
        retired_on=None,
        note=clean_note(note),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="container.register",
        entity_type="container",
        entity_id=registered.id,
        after=registered.payload(),
    )
    return registered


def find_container(connection: sqlite3.Connection, reference: str) -> Container | None:
    """Resolve a container by identifier or serial, case-insensitively."""
    needle = reference.strip()
    row = connection.execute(
        """
        SELECT id, serial, type_id, state, holder_party_id, acquired_on, retired_on, note
        FROM containers
        WHERE id = ? OR upper(serial) = upper(?)
        """,
        (needle, needle),
    ).fetchone()
    return None if row is None else _container(row)


def require_container(connection: sqlite3.Connection, reference: str) -> Container:
    """Resolve a container or refuse the request."""
    container = find_container(connection, reference)
    if container is None:
        raise NotFoundError(
            f"no container matches {reference!r}",
            code="container.unknown",
            reference=reference,
        )
    return container


def list_containers(
    connection: sqlite3.Connection,
    *,
    type_reference: str | None = None,
    state: ContainerState | None = None,
    holder_reference: str | None = None,
    note_search: str | None = None,
    tag: str | None = None,
    limit: int = 200,
) -> list[Container]:
    """Containers by serial, filtered by type, state, holder and what the yard noted."""
    clauses: list[str] = []
    parameters: dict[str, Any] = {"limit": limit}
    if type_reference is not None:
        clauses.append("c.type_id = :type_id")
        parameters["type_id"] = require_type(connection, type_reference).id
    if state is not None:
        clauses.append("c.state = :state")
        parameters["state"] = state.value
    if holder_reference is not None:
        clauses.append("c.holder_party_id = :holder_id")
        parameters["holder_id"] = require_party(connection, holder_reference).id
    if tag is not None and tag.strip():
        clauses.append("c.holder_party_id IN (SELECT party_id FROM party_tags WHERE tag = :tag)")
        parameters["tag"] = " ".join(tag.split()).lower()
    if note_search is not None and note_search.strip():
        clauses.append("COALESCE(c.note, '') LIKE :note_search")
        parameters["note_search"] = f"%{note_search.strip()}%"
    sql = """
        SELECT c.id, c.serial, c.type_id, c.state, c.holder_party_id, c.acquired_on,
               c.retired_on, c.note
        FROM containers AS c
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    rows = connection.execute(sql + " ORDER BY c.serial LIMIT :limit", parameters).fetchall()
    return [_container(row) for row in rows]


def transition(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    container: Container,
    kind: MovementKind,
    new_state: ContainerState,
    holder_party_id: str | None,
    occurred_on: date,
) -> Container:
    """Persist one legal state change and sign it."""
    if is_terminal(container.state):
        raise RuleViolation(
            f"container {container.serial} is {container.state.value} and cannot move",
            code="state.terminal",
            serial=container.serial,
            state=container.state.value,
        )
    retired_on = to_iso_date(occurred_on) if new_state is ContainerState.SCRAPPED else None
    connection.execute(
        """
        UPDATE containers
        SET state = ?, holder_party_id = ?, retired_on = COALESCE(?, retired_on)
        WHERE id = ?
        """,
        (new_state.value, holder_party_id, retired_on, container.id),
    )
    moved = Container(
        id=container.id,
        serial=container.serial,
        type_id=container.type_id,
        state=new_state,
        holder_party_id=holder_party_id,
        acquired_on=container.acquired_on,
        retired_on=occurred_on if retired_on is not None else container.retired_on,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action=f"container.{kind.value}",
        entity_type="container",
        entity_id=container.id,
        before=container.payload(),
        after=moved.payload(),
    )
    return moved


def state_counts(connection: sqlite3.Connection, *, type_id: str | None = None) -> dict[str, int]:
    """How many containers sit in each state, optionally for one type."""
    sql = "SELECT state, count(*) AS total FROM containers"
    parameters: dict[str, Any] = {}
    if type_id is not None:
        sql += " WHERE type_id = :type_id"
        parameters["type_id"] = type_id
    rows = connection.execute(sql + " GROUP BY state", parameters).fetchall()
    return {str(row["state"]): int(row["total"]) for row in rows}


def _container(row: sqlite3.Row) -> Container:
    fields: dict[str, Any] = dict(row)
    retired = fields["retired_on"]
    return Container(
        id=str(fields["id"]),
        serial=str(fields["serial"]),
        type_id=str(fields["type_id"]),
        state=ContainerState(str(fields["state"])),
        holder_party_id=None
        if fields["holder_party_id"] is None
        else str(fields["holder_party_id"]),
        acquired_on=parse_iso_date(str(fields["acquired_on"]), field="acquired_on"),
        retired_on=None if retired is None else parse_iso_date(str(retired), field="retired_on"),
        note=None if fields.get("note") is None else str(fields["note"]),
    )


@dataclass(frozen=True)
class ContainerStep:
    """One movement a container took part in."""

    movement_id: str
    occurred_on: date
    kind: str
    from_party: str
    to_party: str
    reference: str
    actor_name: str
    recorded_at: str


def history(connection: sqlite3.Connection, *, container_id: str) -> list[ContainerStep]:
    """Every movement that touched one container, oldest first.

    The state column says where a container is now; this says how it got there,
    which is what an operator needs when a customer disputes a charge.
    """
    rows = connection.execute(
        """
        SELECT m.id AS movement_id, m.occurred_on, m.kind, m.reference, m.recorded_at,
               f.code AS from_party, t.code AS to_party, a.name AS actor_name
        FROM movement_containers AS mc
        JOIN movements AS m ON m.id = mc.movement_id
        JOIN actors AS a ON a.id = m.actor_id
        LEFT JOIN parties AS f ON f.id = m.from_party_id
        LEFT JOIN parties AS t ON t.id = m.to_party_id
        WHERE mc.container_id = :container_id
        ORDER BY m.occurred_on, m.recorded_at, m.id
        """,
        {"container_id": container_id},
    ).fetchall()
    return [
        ContainerStep(
            movement_id=str(row["movement_id"]),
            occurred_on=parse_iso_date(str(row["occurred_on"]), field="occurred_on"),
            kind=str(row["kind"]),
            from_party=str(row["from_party"] or ""),
            to_party=str(row["to_party"] or ""),
            reference=str(row["reference"] or ""),
            actor_name=str(row["actor_name"]),
            recorded_at=str(row["recorded_at"]),
        )
        for row in rows
    ]
