"""Actors: the people and processes that sign changes.

The first actor is created while the table is empty; after that only a
supervisor may add one. That keeps a fresh ledger usable without letting any
operator mint signatures for itself later.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from tarekeep.clock import Clock
from tarekeep.domain import audit
from tarekeep.domain.permissions import require_capability
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import ACTOR
from tarekeep.spec.enums import ActorRole, Capability
from tarekeep.spec.models import Actor
from tarekeep.store.sequences import next_identifier

MAX_NAME_LENGTH = 80


def clean_name(raw: str, *, field: str = "name") -> str:
    """Collapse whitespace and refuse a name that is blank or absurdly long."""
    name = " ".join(raw.split())
    if not name:
        raise InputError(f"{field} must not be blank", code="input.blank_name", field=field)
    if len(name) > MAX_NAME_LENGTH:
        raise InputError(
            f"{field} must be at most {MAX_NAME_LENGTH} characters",
            code="input.name_too_long",
            field=field,
            length=len(name),
        )
    return name


def create_actor(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    name: str,
    role: ActorRole,
    created_by: Actor | None,
) -> Actor:
    """Create an actor, bootstrapping the first one without a signer."""
    cleaned = clean_name(name, field="actor name")
    existing = connection.execute("SELECT count(*) FROM actors").fetchone()[0]
    if existing == 0:
        if created_by is not None:  # pragma: no cover - unreachable through the CLI
            raise RuleViolation(
                "the first actor is created without a signer",
                code="actor.bootstrap",
            )
    else:
        if created_by is None:
            raise RuleViolation(
                "only the first actor may be created without a signer",
                code="actor.bootstrap_closed",
            )
        require_capability(created_by, Capability.MANAGE_MASTER_DATA)
    _refuse_duplicate_name(connection, cleaned)
    actor_id = next_identifier(connection, ACTOR)
    try:
        connection.execute(
            "INSERT INTO actors (id, name, role, active, created_at) VALUES (?, ?, ?, 1, ?)",
            (actor_id, cleaned, role.value, clock.now().isoformat()),
        )
    except sqlite3.IntegrityError as exc:  # pragma: no cover - guarded by the name check
        raise ConflictError(
            f"an actor named {cleaned} already exists",
            code="actor.duplicate",
            name=cleaned,
        ) from exc
    created = Actor(id=actor_id, name=cleaned, role=role, active=True)
    audit.record(
        connection,
        clock,
        actor=created_by if created_by is not None else created,
        action="actor.create",
        entity_type="actor",
        entity_id=created.id,
        after=created.payload(),
    )
    return created


def find_actor(connection: sqlite3.Connection, reference: str) -> Actor | None:
    """Resolve an actor by identifier or by exact name, case-insensitively."""
    needle = reference.strip()
    row = connection.execute(
        "SELECT id, name, role, active FROM actors WHERE id = ? OR lower(name) = lower(?)",
        (needle, needle),
    ).fetchone()
    return None if row is None else _actor(row)


def require_actor(connection: sqlite3.Connection, reference: str) -> Actor:
    """Resolve an actor or refuse the request."""
    actor = find_actor(connection, reference)
    if actor is None:
        raise NotFoundError(
            f"no actor matches {reference!r}",
            code="actor.unknown",
            reference=reference,
        )
    return actor


def list_actors(connection: sqlite3.Connection, *, include_inactive: bool = False) -> list[Actor]:
    """Every actor, oldest first, optionally including deactivated ones."""
    sql = "SELECT id, name, role, active FROM actors"
    if not include_inactive:
        sql += " WHERE active = 1"
    rows = connection.execute(sql + " ORDER BY id").fetchall()
    return [_actor(row) for row in rows]


def rename_actor(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    name: str,
) -> Actor:
    """Change an actor's display name, keeping its signature history intact."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_actor(connection, reference)
    cleaned = clean_name(name, field="actor name")
    _refuse_duplicate_name(connection, cleaned, except_id=target.id)
    try:
        connection.execute("UPDATE actors SET name = ? WHERE id = ?", (cleaned, target.id))
    except sqlite3.IntegrityError as exc:  # pragma: no cover - guarded by the name check
        raise ConflictError(
            f"an actor named {cleaned} already exists",
            code="actor.duplicate",
            name=cleaned,
        ) from exc
    renamed = Actor(id=target.id, name=cleaned, role=target.role, active=target.active)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="actor.rename",
        entity_type="actor",
        entity_id=target.id,
        before=target.payload(),
        after=renamed.payload(),
    )
    return renamed


def set_active(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    active: bool,
) -> Actor:
    """Activate or deactivate an actor; nobody may deactivate themselves."""
    require_capability(actor, Capability.MANAGE_MASTER_DATA)
    target = require_actor(connection, reference)
    if not active and target.id == actor.id:
        raise RuleViolation(
            "an actor may not deactivate itself",
            code="actor.self_deactivation",
            actor=actor.name,
        )
    connection.execute("UPDATE actors SET active = ? WHERE id = ?", (1 if active else 0, target.id))
    updated = Actor(id=target.id, name=target.name, role=target.role, active=active)
    audit.record(
        connection,
        clock,
        actor=actor,
        action="actor.activate" if active else "actor.deactivate",
        entity_type="actor",
        entity_id=target.id,
        before=target.payload(),
        after=updated.payload(),
    )
    return updated


def _refuse_duplicate_name(
    connection: sqlite3.Connection, name: str, *, except_id: str | None = None
) -> None:
    """Actor names are compared case-insensitively, as the lookup does."""
    row = connection.execute(
        "SELECT id FROM actors WHERE lower(name) = lower(?) AND id IS NOT ?",
        (name, except_id),
    ).fetchone()
    if row is not None:
        raise ConflictError(
            f"an actor named {name} already exists",
            code="actor.duplicate",
            name=name,
        )


def _actor(row: sqlite3.Row) -> Actor:
    fields: dict[str, Any] = dict(row)
    return Actor(
        id=str(fields["id"]),
        name=str(fields["name"]),
        role=ActorRole(str(fields["role"])),
        active=bool(fields["active"]),
    )
