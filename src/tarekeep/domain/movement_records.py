"""Reading and writing the movement records themselves.

A movement is one signed transaction: a kind, a type, a quantity, the two
locations it moves between, the date it happened and who recorded it. For a
serial-tracked type the containers it touched are linked beside it, so one
issue of ten kegs is one movement with ten links rather than ten movements.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import Clock, from_timestamp, parse_iso_date, to_iso_date, to_timestamp
from tarekeep.domain import audit, periods
from tarekeep.domain.reservation_capacity import protect_promises
from tarekeep.errors import InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import MOVEMENT
from tarekeep.spec.enums import MovementKind
from tarekeep.spec.models import Actor, Movement
from tarekeep.store.sequences import next_identifier

MAX_REFERENCE_LENGTH = 60
MAX_NOTE_LENGTH = 500


def clean_text(raw: str | None, *, field: str, limit: int) -> str | None:
    """Trim a free-text field, refusing one that is only whitespace or too long."""
    if raw is None:
        return None
    text = " ".join(raw.split())
    if not text:
        return None
    if len(text) > limit:
        raise InputError(
            f"{field} must be at most {limit} characters",
            code="input.text_too_long",
            field=field,
            length=len(text),
        )
    return text


def check_docket(
    connection: sqlite3.Connection,
    *,
    kind: MovementKind,
    party_id: str,
    type_id: str,
    quantity: int,
    reference: str | None,
    on: date,
) -> None:
    """A customer count may already have booked the delivery on that day."""
    docket = clean_text(reference, field="reference", limit=MAX_REFERENCE_LENGTH)
    row = connection.execute(
        f"""SELECT m.id, m.reference FROM movements AS m
            WHERE m.kind = :kind AND m.type_id = :type AND m.quantity = :quantity
              AND (m.to_party_id = :party OR m.from_party_id = :party)
              AND (m.reference = :docket OR
                   (m.occurred_on = :day AND m.reference IN
                    (SELECT 'count ' || id FROM count_sessions WHERE location_party_id = :party)))
              AND {live_movement("m")}
            ORDER BY m.id LIMIT 1""",
        {
            "kind": kind.value,
            "party": party_id,
            "type": type_id,
            "quantity": quantity,
            "docket": docket,
            "day": on.isoformat(),
        },
    ).fetchone()
    if row:
        raise RuleViolation(
            f"{row['reference']} already booked as {row['id']}. "
            "Use --allow-duplicate for a separate movement.",
            code="movement.duplicate",
            movement=str(row["id"]),
        )


def insert(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    kind: MovementKind,
    type_id: str,
    quantity: int,
    from_party_id: str | None,
    to_party_id: str | None,
    occurred_on: date,
    reference: str | None = None,
    note: str | None = None,
    adjust_delta: int | None = None,
    over_promise: str | None = None,
    over_cap_note: str | None = None,
    over_cap_by: str | None = None,
    reverses_movement_id: str | None = None,
    takes_less: bool = False,
) -> Movement:
    """Write the movement row and sign it.

    A movement records something that happened, so it cannot be dated after today:
    a return dated next month would already have moved the liability while no
    statement for any month yet written could show it.

    An issue that replaces a larger one ``takes_less``: it gives stock back to the yard, so
    the promises to others have nothing to object to.
    """
    periods.require_open(connection, occurred_on)
    periods.require_not_future(clock, occurred_on, code="movement.in_future", subject="movement")
    over_promise = clean_text(over_promise, field="over-promise reason", limit=MAX_NOTE_LENGTH)
    if kind is MovementKind.ISSUE and to_party_id and not (reverses_movement_id or takes_less):
        protect_promises(
            connection,
            actor=actor,
            type_id=type_id,
            party_id=to_party_id,
            quantity=quantity,
            today=clock.now().date(),
            reason=over_promise,
        )
    movement_id = next_identifier(connection, MOVEMENT)
    movement = Movement(
        id=movement_id,
        kind=kind,
        type_id=type_id,
        quantity=quantity,
        from_party_id=from_party_id,
        to_party_id=to_party_id,
        occurred_on=occurred_on,
        reference=clean_text(reference, field="reference", limit=MAX_REFERENCE_LENGTH),
        note=clean_text(note, field="note", limit=MAX_NOTE_LENGTH),
        actor_id=actor.id,
        recorded_at=clock.now(),
    )
    connection.execute(
        """
        INSERT INTO movements
            (id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
             reference, note, actor_id, recorded_at, adjust_delta, over_cap_note,
             over_cap_by, reverses_movement_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            movement.id,
            movement.kind.value,
            movement.type_id,
            movement.quantity,
            movement.from_party_id,
            movement.to_party_id,
            to_iso_date(movement.occurred_on),
            movement.reference,
            movement.note,
            movement.actor_id,
            to_timestamp(movement.recorded_at),
            adjust_delta,
            over_cap_note,
            over_cap_by,
            reverses_movement_id,
        ),
    )
    if over_promise:
        connection.execute(
            "UPDATE movements SET over_promise_note=? WHERE id=?", (over_promise, movement.id)
        )
    audit.record(
        connection,
        clock,
        actor=actor,
        action=f"movement.{kind.value}",
        entity_type="movement",
        entity_id=movement.id,
        after={
            **movement.payload(),
            "over_promise_note": over_promise,
            "over_cap_note": over_cap_note,
            "over_cap_by": over_cap_by,
        },
    )
    return movement


def link_containers(
    connection: sqlite3.Connection, *, movement_id: str, container_ids: tuple[str, ...]
) -> None:
    """Attach the containers a movement touched."""
    connection.executemany(
        "INSERT INTO movement_containers (movement_id, container_id) VALUES (?, ?)",
        [(movement_id, container_id) for container_id in container_ids],
    )


def container_ids_for(connection: sqlite3.Connection, movement_id: str) -> tuple[str, ...]:
    """The containers linked to a movement, in registration order."""
    rows = connection.execute(
        """
        SELECT container_id FROM movement_containers
        WHERE movement_id = ? ORDER BY container_id
        """,
        (movement_id,),
    ).fetchall()
    return tuple(str(row[0]) for row in rows)


def for_party(
    connection: sqlite3.Connection,
    *,
    party_id: str,
    since: date | None = None,
    until: date | None = None,
    limit: int = 500,
) -> list[Movement]:
    """Movements that touched a party, oldest first, optionally within a period."""
    clauses = ["(from_party_id = :party_id OR to_party_id = :party_id)"]
    parameters: dict[str, Any] = {"party_id": party_id, "limit": limit}
    if since is not None:
        clauses.append("occurred_on >= :since")
        parameters["since"] = to_iso_date(since)
    if until is not None:
        clauses.append("occurred_on <= :until")
        parameters["until"] = to_iso_date(until)
    sql = (
        "SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on, "
        "reference, note, actor_id, recorded_at FROM movements WHERE "
        + " AND ".join(clauses)
        + " ORDER BY occurred_on, id LIMIT :limit"
    )
    rows = connection.execute(sql, parameters).fetchall()
    return [_movement(row) for row in rows]


def _flag_clauses(column: str, wanted: bool | None) -> list[str]:
    """One clause for a three-state flag: only the ones set, only the ones not, or all."""
    if wanted is None:
        return []
    return [f"{column} IS {'NOT ' if wanted else ''}NULL"]


def _filters(
    *,
    limit: int,
    type_id: str | None,
    party_id: str | None,
    actor_id: str | None,
    kind: MovementKind | None,
    since: date | None,
    until: date | None,
    corrections: bool | None,
    over_cap: bool | None,
    search: str | None,
    min_quantity: int | None,
    max_quantity: int | None,
    tag: str | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """The WHERE clauses and bindings behind one narrowing of the journal."""
    clauses: list[str] = []
    parameters: dict[str, Any] = {"limit": limit}
    if type_id is not None:
        clauses.append("type_id = :type_id")
        parameters["type_id"] = type_id
    if party_id is not None:
        clauses.append("(from_party_id = :party_id OR to_party_id = :party_id)")
        parameters["party_id"] = party_id
    if tag is not None and tag.strip():
        clauses.append(
            "(from_party_id IN (SELECT party_id FROM party_tags WHERE tag = :tag) "
            "OR to_party_id IN (SELECT party_id FROM party_tags WHERE tag = :tag))"
        )
        parameters["tag"] = " ".join(tag.split()).lower()
    if actor_id is not None:
        clauses.append("actor_id = :actor_id")
        parameters["actor_id"] = actor_id
    if kind is not None:
        clauses.append("kind = :kind")
        parameters["kind"] = kind.value
    if since is not None:
        clauses.append("occurred_on >= :since")
        parameters["since"] = to_iso_date(since)
    if until is not None:
        clauses.append("occurred_on <= :until")
        parameters["until"] = to_iso_date(until)
    clauses.extend(_flag_clauses("reverses_movement_id", corrections))
    clauses.extend(_flag_clauses("over_cap_note", over_cap))
    if search is not None and search.strip():
        clauses.append("(COALESCE(note, '') LIKE :search OR COALESCE(reference, '') LIKE :search)")
        parameters["search"] = f"%{search.strip()}%"
    if min_quantity is not None:
        clauses.append("quantity >= :min_quantity")
        parameters["min_quantity"] = min_quantity
    if max_quantity is not None:
        clauses.append("quantity <= :max_quantity")
        parameters["max_quantity"] = max_quantity
    return clauses, parameters


def recent(
    connection: sqlite3.Connection,
    *,
    limit: int = 50,
    type_id: str | None = None,
    party_id: str | None = None,
    actor_id: str | None = None,
    kind: MovementKind | None = None,
    since: date | None = None,
    until: date | None = None,
    corrections: bool | None = None,
    over_cap: bool | None = None,
    search: str | None = None,
    min_quantity: int | None = None,
    max_quantity: int | None = None,
    tag: str | None = None,
) -> list[Movement]:
    """The newest movements, narrowed by any of the filters given.

    Every filter narrows the query rather than the result, so a limit of fifty
    still means fifty rows when the filter matches that many.
    """
    clauses, parameters = _filters(
        limit=limit,
        type_id=type_id,
        party_id=party_id,
        actor_id=actor_id,
        kind=kind,
        since=since,
        until=until,
        corrections=corrections,
        over_cap=over_cap,
        search=search,
        min_quantity=min_quantity,
        max_quantity=max_quantity,
        tag=tag,
    )
    sql = """
        SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
               reference, note, actor_id, recorded_at
        FROM movements
    """
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    rows = connection.execute(
        sql + " ORDER BY occurred_on DESC, id DESC LIMIT :limit", parameters
    ).fetchall()
    return [_movement(row) for row in rows]


def _movement(row: sqlite3.Row) -> Movement:
    fields: dict[str, Any] = dict(row)
    return Movement(
        id=str(fields["id"]),
        kind=MovementKind(str(fields["kind"])),
        type_id=str(fields["type_id"]),
        quantity=int(fields["quantity"]),
        from_party_id=None if fields["from_party_id"] is None else str(fields["from_party_id"]),
        to_party_id=None if fields["to_party_id"] is None else str(fields["to_party_id"]),
        occurred_on=parse_iso_date(str(fields["occurred_on"]), field="occurred_on"),
        reference=None if fields["reference"] is None else str(fields["reference"]),
        note=None if fields["note"] is None else str(fields["note"]),
        actor_id=str(fields["actor_id"]),
        recorded_at=from_timestamp(str(fields["recorded_at"])),
    )


def by_id(connection: sqlite3.Connection, movement_id: str) -> Movement:
    """One movement, or a refusal naming the id that was asked for."""
    row = connection.execute(
        """
        SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
               reference, note, actor_id, recorded_at
        FROM movements WHERE id = ?
        """,
        (movement_id.strip(),),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no movement matches {movement_id!r}",
            code="movement.unknown",
            movement=movement_id,
        )
    return _movement(row)


def detail(connection: sqlite3.Connection, movement_id: str) -> dict[str, Any]:
    """One movement with everything it touched: containers, lots and signature.

    This is the view an auditor needs: not just what the movement says, but the
    holdings it opened or consumed and the containers it moved.
    """
    row = connection.execute(
        """
        SELECT id, kind, type_id, quantity, from_party_id, to_party_id, occurred_on,
               reference, note, actor_id, recorded_at, over_promise_note
        FROM movements WHERE id = ?
        """,
        (movement_id.strip(),),
    ).fetchone()
    if row is None:
        raise NotFoundError(
            f"no movement matches {movement_id!r}",
            code="movement.unknown",
            movement=movement_id,
        )
    movement = _movement(row)
    opened = connection.execute(
        """
        SELECT id, party_id, rate_cents, quantity_issued, quantity_outstanding, issued_on
        FROM deposit_holdings WHERE issue_movement_id = ? ORDER BY id
        """,
        (movement.id,),
    ).fetchall()
    consumed = connection.execute(
        """
        SELECT hc.holding_id, hc.quantity, h.rate_cents, h.issued_on
        FROM holding_consumptions AS hc
        JOIN deposit_holdings AS h ON h.id = hc.holding_id
        WHERE hc.movement_id = ? ORDER BY hc.holding_id
        """,
        (movement.id,),
    ).fetchall()
    signed = connection.execute(
        """
        SELECT at, actor_id, action FROM audit_events
        WHERE entity_type = 'movement' AND entity_id = ? ORDER BY position
        """,
        (movement.id,),
    ).fetchall()
    return {
        "movement": {**movement.payload(), "over_promise_note": row["over_promise_note"]},
        "container_ids": list(container_ids_for(connection, movement.id)),
        "holdings_opened": [
            {
                "id": str(item["id"]),
                "party_id": str(item["party_id"]),
                "rate_cents": int(item["rate_cents"]),
                "quantity_issued": int(item["quantity_issued"]),
                "quantity_outstanding": int(item["quantity_outstanding"]),
                "issued_on": str(item["issued_on"]),
            }
            for item in opened
        ],
        "holdings_consumed": [
            {
                "holding_id": str(item["holding_id"]),
                "quantity": int(item["quantity"]),
                "rate_cents": int(item["rate_cents"]),
                "issued_on": str(item["issued_on"]),
            }
            for item in consumed
        ],
        "audit": [
            {
                "at": str(item["at"]),
                "actor_id": str(item["actor_id"]),
                "action": str(item["action"]),
            }
            for item in signed
        ],
    }


def live_movement(alias: str, through: str = "NULL") -> str:
    """The SQL that says a movement still stands.

    A movement that was reversed is history, and the reversal beside it is the correction: a
    report that counts both counts the same stock twice. Every read that asks what a party did
    has to use the same definition, so it is written once here.
    """
    return (
        f"{alias}.reverses_movement_id IS NULL"
        f" AND {alias}.id NOT IN ("
        f"SELECT r.reverses_movement_id FROM movements AS r"
        f" WHERE r.reverses_movement_id IS NOT NULL"
        f" AND ({through} IS NULL OR r.occurred_on <= {through}))"
    )


# The reference a booked difference carries, so every read can tell it from a visit.
CORRECTION_OF = "correction of "


def came_back(alias: str, through: str = "NULL") -> str:
    """The SQL that says a return stands and brought stock back.

    Taking an issue down by a few is booked as a return of the difference. It puts the
    docket right; nobody brought anything back.
    """
    return (
        f"{alias}.kind = 'return' AND {live_movement(alias, through)}"
        f" AND COALESCE({alias}.reference, '') NOT LIKE '{CORRECTION_OF}%'"
    )
