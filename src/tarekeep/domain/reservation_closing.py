"""Ending a promise: kept, dropped or lapsed.

A promise is closed by a status rather than deleted, so a cancelled order still
reads and a report of promises kept against promises broken adds up. Every close
is one audit event with the promise as it stood before and after.
"""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from tarekeep.clock import Clock, to_iso_date, to_timestamp
from tarekeep.domain import audit
from tarekeep.domain.movement_records import live_movement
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
    movement_id: str | None = None,
    by_hand: bool = False,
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
        SET status = ?, closed_at = ?, closed_by = ?, close_note = ?,movement_id=?,by_hand=?
        WHERE id = ?
        """,
        (status.value, to_timestamp(now), actor.id, note, movement_id, by_hand, reservation.id),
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
        movement_id=movement_id,
        by_hand=by_hand,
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
    movement_id: str | None = None,
    by_hand: bool = False,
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
    note = clean_note(note, field="close note")
    if reservation.status is ReservationStatus.OPEN:
        if by_hand:
            if movement_id is not None or not note:
                raise RuleViolation(
                    'use --by-hand with --note "reason" and no --movement',
                    code="reservation.manual_note",
                )
        else:
            rows = connection.execute(
                f"""SELECT m.id,m.quantity FROM movements m
                   WHERE m.kind='issue' AND m.to_party_id=? AND m.type_id=?
                     AND (? IS NULL OR m.id=?) AND {live_movement("m")}
                     AND m.occurred_on >= (SELECT substr(created_at, 1, 10)
                                           FROM reservations WHERE id = ?)
                     AND NOT EXISTS(SELECT 1 FROM reservations r WHERE r.movement_id=m.id)
                   ORDER BY m.occurred_on,m.id""",
                (
                    reservation.party_id,
                    reservation.type_id,
                    movement_id,
                    movement_id,
                    reservation.id,
                ),
            ).fetchall()
            fits = [row for row in rows if row[1] >= reservation.quantity] or rows
            if len(fits) != 1:
                choices = ", ".join(f"{mid} ({qty})" for mid, qty in fits)
                problem = (
                    f"several issues fit ({choices})"
                    if choices
                    else "no unused live issue since the promise fits"
                )
                raise RuleViolation(
                    f"{problem} for {reservation.id}. Use --movement with a matching issue ID "
                    'or --by-hand --note "reason" if no stock went out.',
                    code="reservation.issue_required",
                )
            movement_id, quantity = fits[0]
            _check_quantity(reservation, quantity, note)
    return _close(
        connection,
        clock,
        actor=actor,
        reservation=reservation,
        status=ReservationStatus.FULFILLED,
        by_hand=by_hand,
        movement_id=movement_id,
        note=note,
        action="reservation.fulfil",
    )


def _check_quantity(reservation: Reservation, quantity: int, note: str | None) -> None:
    if quantity < reservation.quantity and not note:
        raise RuleViolation(
            f"reservation {reservation.id} promises {reservation.quantity}, "
            f"only {quantity} issued. "
            'Use --note "reason" to accept a smaller issue.',
            code="reservation.quantity_mismatch",
            reservation_id=reservation.id,
            promised=reservation.quantity,
            issued=quantity,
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
    note: str | None = None,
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
    return fulfil_reservation(
        connection,
        clock,
        actor=actor,
        reference=reference,
        movement_id=movement_id,
        note=note if quantity < reservation.quantity else f"issued as {movement_id}",
    )


def kept_by(connection: sqlite3.Connection, movement_id: str) -> Reservation | None:
    """The promise an issue kept, if it kept one."""
    row = connection.execute(
        "SELECT * FROM reservations WHERE movement_id = ?", (movement_id,)
    ).fetchone()
    return None if row is None else reservation_from_row(row)


def reopen_for_cancelled_issue(
    connection: sqlite3.Connection, clock: Clock, *, actor: Actor, movement_id: str
) -> Reservation | None:
    """Put a promise back once the issue that kept it is cancelled.

    The stock is in the yard again, so the promise holds it again. When its last
    day has gone by nobody can collect it any more, and it lapses at once.
    """
    kept = kept_by(connection, movement_id)
    if kept is None:
        return None
    opened = replace(
        kept,
        status=ReservationStatus.OPEN,
        closed_at=None,
        close_note=None,
        movement_id=None,
    )
    connection.execute(
        """UPDATE reservations SET status = ?, closed_at = NULL, closed_by = NULL,
           close_note = NULL, movement_id = NULL WHERE id = ?""",
        (opened.status.value, kept.id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="reservation.reopen",
        entity_type="reservation",
        entity_id=kept.id,
        before=kept.payload(),
        after=opened.payload(),
    )
    if opened.expires_on >= clock.now().date():
        return opened
    return _close(
        connection,
        clock,
        actor=actor,
        reservation=opened,
        status=ReservationStatus.EXPIRED,
        note=f"{movement_id} cancelled",
        action="reservation.expire",
    )


def follow_correction(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    old_movement: str,
    new_movement: str,
    was: int,
    quantity: int,
    reason: str,
) -> None:
    """Keep a promise on the docket that replaced its issue, and say why it is short."""
    kept = kept_by(connection, old_movement)
    if kept is None:
        return
    note = kept.close_note
    if quantity < kept.quantity:
        note = reason
    elif was < kept.quantity or note == f"issued as {old_movement}":
        note = f"issued as {new_movement}"
    moved = replace(kept, movement_id=new_movement, close_note=note)
    if moved == kept:
        return
    connection.execute(
        "UPDATE reservations SET movement_id = ?, close_note = ? WHERE id = ?",
        (new_movement, note, kept.id),
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="reservation.correct",
        entity_type="reservation",
        entity_id=kept.id,
        before=kept.payload(),
        after=moved.payload(),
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
