"""The signed change log.

Every write in the tool goes through :func:`record` in the same transaction as
the change it describes. The signature is attribution, not authentication:
the actor is whoever the caller named, and ``SECURITY.md`` says so plainly
rather than implying more.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from datetime import date
from typing import Any

from tarekeep.clock import Clock, from_timestamp, to_iso_date, to_timestamp
from tarekeep.errors import InputError
from tarekeep.spec.models import Actor, AuditEvent


def canonical(payload: Mapping[str, Any] | None) -> str | None:
    """Serialise a before/after image so equal records compare equal."""
    if payload is None:
        return None
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def record(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: str,
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
) -> None:
    """Append one signed event describing a change."""
    if not action.strip():
        raise InputError("an audit event needs an action", code="audit.missing_action")
    if not entity_type.strip():
        raise InputError("an audit event needs an entity type", code="audit.missing_entity")
    if not actor.id.strip():  # pragma: no cover - the actor model cannot hold a blank id
        raise InputError("an audit event needs a named actor", code="audit.missing_actor")
    connection.execute(
        """
        INSERT INTO audit_events
            (at, actor_id, action, entity_type, entity_id, before_json, after_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            to_timestamp(clock.now()),
            actor.id,
            action,
            entity_type,
            entity_id,
            canonical(before),
            canonical(after),
        ),
    )


def events_for(
    connection: sqlite3.Connection, *, entity_type: str, entity_id: str
) -> list[AuditEvent]:
    """Every recorded change to one entity, oldest first."""
    rows = connection.execute(
        """
        SELECT position, at, actor_id, action, entity_type, entity_id, before_json, after_json
        FROM audit_events
        WHERE entity_type = ? AND entity_id = ?
        ORDER BY position
        """,
        (entity_type, entity_id),
    ).fetchall()
    return [_event(row) for row in rows]


def recent(connection: sqlite3.Connection, *, limit: int) -> list[AuditEvent]:
    """The most recent events across the whole ledger, newest first."""
    rows = connection.execute(
        """
        SELECT position, at, actor_id, action, entity_type, entity_id, before_json, after_json
        FROM audit_events
        ORDER BY position DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [_event(row) for row in rows]


def trail_by_actor(
    connection: sqlite3.Connection,
    *,
    since: date | None = None,
    until: date | None = None,
    entity_type: str | None = None,
) -> list[tuple[str, int]]:
    """How many signed changes each person made, most first.

    A review starts with the shape of the record: who is signing most, and whether that
    matches who is supposed to be doing the work. Reading it off the event list means
    counting by hand.
    """
    clauses: list[str] = []
    parameters: dict[str, object] = {}
    if entity_type is not None:
        clauses.append("e.entity_type = :entity_type")
        parameters["entity_type"] = entity_type
    if since is not None:
        clauses.append("substr(e.at, 1, 10) >= :since")
        parameters["since"] = to_iso_date(since)
    if until is not None:
        clauses.append("substr(e.at, 1, 10) <= :until")
        parameters["until"] = to_iso_date(until)
    where = "" if not clauses else "WHERE " + " AND ".join(clauses)
    rows = connection.execute(
        f"""
        SELECT a.name AS actor_name, COUNT(*) AS events
        FROM audit_events AS e
        JOIN actors AS a ON a.id = e.actor_id
        {where}
        GROUP BY a.name
        ORDER BY COUNT(*) DESC, a.name
        """,
        parameters,
    ).fetchall()
    return [(str(row["actor_name"]), int(row["events"])) for row in rows]


def trail(
    connection: sqlite3.Connection,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    actor_name: str | None = None,
    action_prefix: str | None = None,
    since: date | None = None,
    until: date | None = None,
    limit: int = 200,
) -> list[AuditEvent]:
    """The signed record, narrowed the ways an auditor asks for it.

    Every question about who changed what is a filter on this one table: one party, one
    actor, one kind of action, one month. The reads that existed answered a single entity
    or the newest page, which left "what did this person do in March" to reading the whole
    ledger in order.
    """
    clauses: list[str] = []
    parameters: dict[str, object] = {"limit": limit}
    if entity_type is not None:
        clauses.append("e.entity_type = :entity_type")
        parameters["entity_type"] = entity_type
    if entity_id is not None:
        clauses.append("e.entity_id = :entity_id")
        parameters["entity_id"] = entity_id
    if actor_name is not None:
        clauses.append("a.name = :actor_name")
        parameters["actor_name"] = actor_name
    if action_prefix is not None:
        clauses.append("e.action LIKE :action_prefix")
        parameters["action_prefix"] = f"{action_prefix}%"
    if since is not None:
        clauses.append("substr(e.at, 1, 10) >= :since")
        parameters["since"] = to_iso_date(since)
    if until is not None:
        clauses.append("substr(e.at, 1, 10) <= :until")
        parameters["until"] = to_iso_date(until)
    where = "" if not clauses else "WHERE " + " AND ".join(clauses)
    rows = connection.execute(
        f"""
        SELECT e.position, e.at, e.actor_id, e.action, e.entity_type, e.entity_id,
               e.before_json, e.after_json
        FROM audit_events AS e
        LEFT JOIN actors AS a ON a.id = e.actor_id
        {where}
        ORDER BY e.position DESC
        LIMIT :limit
        """,
        parameters,
    ).fetchall()
    return [_event(row) for row in rows]


def _event(row: sqlite3.Row) -> AuditEvent:
    return AuditEvent(
        position=int(row["position"]),
        at=from_timestamp(str(row["at"])),
        actor_id=str(row["actor_id"]),
        action=str(row["action"]),
        entity_type=str(row["entity_type"]),
        entity_id=str(row["entity_id"]),
        before=_image(row["before_json"]),
        after=_image(row["after_json"]),
    )


def _image(raw: object) -> dict[str, Any] | None:
    if raw is None:
        return None
    decoded: dict[str, Any] = json.loads(str(raw))
    return decoded
