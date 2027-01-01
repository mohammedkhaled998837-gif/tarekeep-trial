"""Promises of stock: what a party is expecting and when.

A pooled type is counted, not serialised, so nothing physically stops two
customers being promised the same crate. The pool's own balance is the only
truth about what is on site, and a promise that the pool cannot cover is worse
than no promise: the truck arrives, the crates are not there, and the operator
finds out in front of the customer.

So every promise is weighed against what is free: what the operator holds at its
own sites, less the promises already standing for that type. A promise lapses at
the end of its expiry day; :func:`expire_due` writes that lapse down, so a stale
promise stops consuming capacity even when nobody remembers it.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from typing import Any

from tarekeep.clock import Clock, from_timestamp, to_iso_date
from tarekeep.domain import audit
from tarekeep.domain.container_types import require_active_type
from tarekeep.domain.parties import require_active_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.reservation_capacity import free_quantity
from tarekeep.errors import ConflictError, InputError, NotFoundError, RuleViolation
from tarekeep.identifiers import RESERVATION
from tarekeep.spec.enums import Capability, PartyRole, ReservationStatus
from tarekeep.spec.models import Actor, ContainerType, Party, Reservation
from tarekeep.store.sequences import next_identifier

MAX_QUANTITY = 1_000_000
MAX_NOTE = 500


def clean_note(raw: str | None, *, field: str) -> str | None:
    """Trim a free-text note, refusing one long enough to be a document."""
    if raw is None:
        return None
    note = raw.strip()
    if not note:
        return None
    if len(note) > MAX_NOTE:
        raise InputError(
            f"a {field} may be at most {MAX_NOTE} characters",
            code="input.note_too_long",
            field=field,
            length=len(note),
        )
    return note


def _check_quantity(quantity: int) -> int:
    if quantity < 1:
        raise InputError(
            "a reservation is for at least one container",
            code="input.invalid_quantity",
            field="quantity",
            value=quantity,
        )
    if quantity > MAX_QUANTITY:
        raise InputError(
            f"a reservation may not exceed {MAX_QUANTITY} containers",
            code="input.invalid_quantity",
            field="quantity",
            value=quantity,
        )
    return quantity


def _promise_is_possible(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    party_reference: str,
    type_reference: str,
    quantity: int,
    pickup_on: date,
    expires_on: date | None,
) -> tuple[Party, ContainerType, date]:
    """Refuse a promise the pool or the calendar cannot carry, and return what it needs."""
    party = require_active_party(connection, party_reference)
    if party.role is not PartyRole.CUSTOMER:
        raise RuleViolation(
            f"{party.code} is a {party.role.value}, so a promise cannot be made to it",
            code="reservation.not_a_customer",
            party=party.code,
            role=party.role.value,
        )
    container_type = require_active_type(connection, type_reference)
    _check_quantity(quantity)
    today = clock.now().date()
    if pickup_on < today:
        raise InputError(
            "a pickup cannot be promised for a day that has passed",
            code="input.pickup_in_past",
            field="pickup_on",
            value=to_iso_date(pickup_on),
            today=to_iso_date(today),
        )
    expiry = pickup_on if expires_on is None else expires_on
    if expiry < pickup_on:
        raise InputError(
            "the hold cannot lapse before the pickup day",
            code="input.expiry_before_pickup",
            field="expires_on",
            value=to_iso_date(expiry),
            pickup_on=to_iso_date(pickup_on),
        )
    free = free_quantity(connection, type_id=container_type.id, as_of=today)
    if quantity > free:
        raise RuleViolation(
            f"{container_type.code} has {free} free, so {quantity} cannot be promised",
            code="reservation.over_capacity",
            type_code=container_type.code,
            free=free,
            requested=quantity,
        )
    return party, container_type, expiry


def _store_reservation(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party: Party,
    container_type: ContainerType,
    quantity: int,
    pickup_on: date,
    expiry: date,
    note: str | None,
) -> Reservation:
    """Write the promise down and sign it."""
    reservation_id = next_identifier(connection, RESERVATION)
    try:
        connection.execute(
            """
            INSERT INTO reservations
                (id, party_id, type_id, quantity, pickup_on, expires_on, status, note,
                 created_at, created_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                reservation_id,
                party.id,
                container_type.id,
                quantity,
                to_iso_date(pickup_on),
                to_iso_date(expiry),
                ReservationStatus.OPEN.value,
                note,
                clock.now().isoformat(),
                actor.id,
            ),
        )
    except sqlite3.IntegrityError as exc:  # pragma: no cover - the identifier is fresh
        raise ConflictError(
            "the reservation could not be stored",
            code="reservation.not_stored",
            reservation_id=reservation_id,
        ) from exc
    created = Reservation(
        id=reservation_id,
        party_id=party.id,
        type_id=container_type.id,
        quantity=quantity,
        pickup_on=pickup_on,
        expires_on=expiry,
        status=ReservationStatus.OPEN,
        note=note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="reservation.create",
        entity_type="reservation",
        entity_id=created.id,
        after=created.payload(),
    )
    return created


def create_reservation(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    party_reference: str,
    type_reference: str,
    quantity: int,
    pickup_on: date,
    expires_on: date | None,
    note: str | None = None,
) -> Reservation:
    """Promise a quantity of one type to a party, if the pool can carry it."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    party, container_type, expiry = _promise_is_possible(
        connection,
        clock,
        party_reference=party_reference,
        type_reference=type_reference,
        quantity=quantity,
        pickup_on=pickup_on,
        expires_on=expires_on,
    )
    return _store_reservation(
        connection,
        clock,
        actor=actor,
        party=party,
        container_type=container_type,
        quantity=quantity,
        pickup_on=pickup_on,
        expiry=expiry,
        note=clean_note(note, field="reservation note"),
    )


def reservation_from_row(row: sqlite3.Row) -> Reservation:
    closed_at = row["closed_at"]
    return Reservation(
        id=str(row["id"]),
        party_id=str(row["party_id"]),
        type_id=str(row["type_id"]),
        quantity=int(row["quantity"]),
        pickup_on=date.fromisoformat(str(row["pickup_on"])),
        expires_on=date.fromisoformat(str(row["expires_on"])),
        status=ReservationStatus(str(row["status"])),
        note=None if row["note"] is None else str(row["note"]),
        closed_at=None if closed_at is None else from_timestamp(str(closed_at)),
        by_hand=bool(row["by_hand"]),
        movement_id=row["movement_id"],
        close_note=None if row["close_note"] is None else str(row["close_note"]),
    )


def find_reservation(connection: sqlite3.Connection, reference: str) -> Reservation | None:
    """Resolve a reservation by identifier, or by its number without the prefix."""
    needle = reference.strip().lower()
    if not needle:
        return None
    row = connection.execute(
        "SELECT * FROM reservations WHERE lower(id) = ? OR id = ?",
        (needle, needle),
    ).fetchone()
    if row is None and needle.isdigit():
        row = connection.execute(
            "SELECT * FROM reservations WHERE id = ?",
            (f"{RESERVATION}-{int(needle):06d}",),
        ).fetchone()
    return None if row is None else reservation_from_row(row)


def require_reservation(connection: sqlite3.Connection, reference: str) -> Reservation:
    """Resolve a reservation or refuse the reference."""
    found = find_reservation(connection, reference)
    if found is None:
        raise NotFoundError(
            f"no reservation matches {reference}",
            code="reservation.not_found",
            reference=reference,
        )
    return found


def list_reservations(
    connection: sqlite3.Connection,
    *,
    as_of: date,
    party_id: str | None = None,
    type_id: str | None = None,
    include_closed: bool = False,
) -> list[Reservation]:
    """Reservations that still stand, soonest pickup first."""
    conditions = [] if include_closed else ["status = :open", "expires_on >= :as_of"]
    parameters: dict[str, Any] = {
        "as_of": to_iso_date(as_of),
        "open": ReservationStatus.OPEN.value,
    }
    if party_id is not None:
        conditions.append("party_id = :party_id")
        parameters["party_id"] = party_id
    if type_id is not None:
        conditions.append("type_id = :type_id")
        parameters["type_id"] = type_id
    where = "" if not conditions else "WHERE " + " AND ".join(conditions)
    rows = connection.execute(
        f"SELECT * FROM reservations {where} ORDER BY pickup_on, id",
        parameters,
    ).fetchall()
    return [reservation_from_row(row) for row in rows]


def party_name(connection: sqlite3.Connection, party_id: str) -> str:
    """The code a person reads off a docket for a party id."""
    row = connection.execute("SELECT code FROM parties WHERE id = ?", (party_id,)).fetchone()
    return "" if row is None else str(row["code"])


def type_code(connection: sqlite3.Connection, type_id: str) -> str:
    """The code behind a type id, refused when the type is gone."""
    row = connection.execute("SELECT code FROM container_types WHERE id = ?", (type_id,)).fetchone()
    if row is None:  # pragma: no cover - the foreign key keeps the row
        raise NotFoundError(
            "the container type behind this reservation is gone",
            code="type.not_found",
            type_id=type_id,
        )
    return str(row["code"])


def describe(
    connection: sqlite3.Connection, reservation: Reservation, *, as_of: date
) -> dict[str, Any]:
    """A reservation with the words a person reads instead of the raw ids."""
    return {
        **reservation.payload(),
        "party_code": party_name(connection, reservation.party_id),
        "type_code": type_code(connection, reservation.type_id),
        "days_to_pickup": (reservation.pickup_on - as_of).days,
    }
