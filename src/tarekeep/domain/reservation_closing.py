"""Ending a promise: kept, dropped or lapsed.

A promise is closed by a status rather than deleted, so a cancelled order still
reads and a report of promises kept against promises broken adds up. Every close
is one audit event with the promise as it stood before and after.
"""

from __future__ import annotations

import sqlite3

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.reservations import (
    clean_note,
    require_reservation,
    reservation_from_row,
)
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, ReservationStatus
from tarekeep.spec.models import Actor, Reservation


def _close(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reservation: Reservation,
    status: ReservationStatus,
    note: str | None,
    action: str,
) -> Reservation:
    if reservation.status is not ReservationStatus.OPEN:
        raise RuleViolation(
            f"reservation {reservation.id} is already {reservation.status.value}",
            code="reservation.already_closed",
            reservation_id=reservation.id,
            status=reservation.status.value,
        )
    now = clock.now()
    connection.execute(
        """
        UPDATE reservations
        SET status = ?, closed_at = ?, closed_by = ?, close_note = ?
        WHERE id = ?
        """,
        (status.value, to_timestamp(now), actor.id, note, reservation.id),
    )
    closed = Reservation(
        id=reservation.id,
        party_id=reservation.party_id,
        type_id=reservation.type_id,
        quantity=reservation.quantity,
        pickup_on=reservation.pickup_on,
        expires_on=reservation.expires_on,
        status=status,
        note=reservation.note,
        closed_at=now,
        close_note=note,
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action=action,
        entity_type="reservation",
        entity_id=closed.id,
        before=reservation.payload(),
        after=closed.payload(),
    )
    return closed


def fulfil_reservation(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    note: str | None = None,
) -> Reservation:
    """Mark the promise kept: the containers went out on the day."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    reservation = require_reservation(connection, reference)
    if reservation.expires_on < clock.now().date() and reservation.status is ReservationStatus.OPEN:
        raise RuleViolation(
            f"reservation {reservation.id} lapsed on {to_iso_date(reservation.expires_on)}",
            code="reservation.lapsed",
            reservation_id=reservation.id,
            expires_on=to_iso_date(reservation.expires_on),
        )
    return _close(
        connection,
        clock,
        actor=actor,
        reservation=reservation,
        status=ReservationStatus.FULFILLED,
        note=clean_note(note, field="close note"),
        action="reservation.fulfil",
    )


def fulfil_for_issue(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    party_id: str,
    type_id: str,
    quantity: int,
    movement_id: str,
) -> Reservation:
    """Close the promise an issue just kept, refusing a mismatch.

    The issue already happened when this runs, inside the same transaction, so a
    refusal rolls the containers back rather than leaving the ledger saying stock
    went out against a promise it does not match.
    """
    reservation = require_reservation(connection, reference)
    if reservation.party_id != party_id:
        raise RuleViolation(
            f"reservation {reservation.id} was promised to another party",
            code="reservation.other_party",
            reservation_id=reservation.id,
        )
    if reservation.type_id != type_id:
        raise RuleViolation(
            f"reservation {reservation.id} is for another container type",
            code="reservation.other_type",
            reservation_id=reservation.id,
        )
    if reservation.quantity != quantity:
        raise RuleViolation(
            f"reservation {reservation.id} promises {reservation.quantity}, not {quantity}",
            code="reservation.quantity_mismatch",
            reservation_id=reservation.id,
            promised=reservation.quantity,
            issued=quantity,
        )
    return _close(
        connection,
        clock,
        actor=actor,
        reservation=reservation,
        status=ReservationStatus.FULFILLED,
        note=f"issued as {movement_id}",
        action="reservation.fulfil",
    )


def cancel_reservation(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    reason: str | None = None,
) -> Reservation:
    """Drop the promise and give its capacity back to the pool."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    reservation = require_reservation(connection, reference)
    return _close(
        connection,
        clock,
        actor=actor,
        reservation=reservation,
        status=ReservationStatus.CANCELLED,
        note=clean_note(reason, field="cancellation reason"),
        action="reservation.cancel",
    )


def expire_due(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
) -> list[Reservation]:
    """Write down every promise whose expiry day has gone by.

    Capacity is already withheld from a lapsed promise by
    :func:`reserved_quantity`; this makes the lapse part of the record, so a
    report of the promises kept and broken adds up.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    today = clock.now().date()
    rows = connection.execute(
        """
        SELECT * FROM reservations
        WHERE status = ? AND expires_on < ?
        ORDER BY expires_on, id
        """,
        (ReservationStatus.OPEN.value, to_iso_date(today)),
    ).fetchall()
    return [
        _close(
            connection,
            clock,
            actor=actor,
            reservation=reservation_from_row(row),
            status=ReservationStatus.EXPIRED,
            note=None,
            action="reservation.expire",
        )
        for row in rows
    ]
