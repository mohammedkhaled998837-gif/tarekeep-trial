"""Pushing a promise's day when the customer calls to move it.

A customer rings on the pickup morning and says next week. The promise is still a promise;
what changed is the day. Cancelling and re-adding it would lose the fact that it was made
once and moved, which is exactly what a promise report reads. So the hold date moves, and
the move is signed like every other change.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock, to_iso_date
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


def extend_reservation(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    reference: str,
    hold_until: date,
    note: str | None = None,
) -> Reservation:
    """Move the last day a promise stands, on an open promise only.

    A promise that was kept, dropped or lapsed is history: moving its date would rewrite
    what the report of promises kept against promises broken counted.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    reservation = require_reservation(connection, reference)
    if reservation.status is not ReservationStatus.OPEN:
        raise RuleViolation(
            f"reservation {reservation.id} is already {reservation.status.value}",
            code="reservation.already_closed",
            reservation_id=reservation.id,
            status=reservation.status.value,
        )
    if hold_until < reservation.pickup_on:
        raise RuleViolation(
            f"reservation {reservation.id} is promised for {reservation.pickup_on.isoformat()}, "
            f"so it cannot be held only until {hold_until.isoformat()}",
            code="reservation.hold_before_pickup",
            reservation_id=reservation.id,
            pickup_on=to_iso_date(reservation.pickup_on),
        )
    if hold_until == reservation.expires_on:
        raise RuleViolation(
            f"reservation {reservation.id} is already held until {hold_until.isoformat()}",
            code="reservation.hold_unchanged",
            reservation_id=reservation.id,
            expires_on=to_iso_date(hold_until),
        )
    connection.execute(
        "UPDATE reservations SET expires_on = ?, note = COALESCE(?, note) WHERE id = ?",
        (to_iso_date(hold_until), clean_note(note, field="note"), reservation.id),
    )
    updated = reservation_from_row(
        connection.execute("SELECT * FROM reservations WHERE id = ?", (reservation.id,)).fetchone()
    )
    audit.record(
        connection,
        clock,
        actor=actor,
        action="reservation.extend",
        entity_type="reservation",
        entity_id=reservation.id,
        before=reservation.payload(),
        after=updated.payload(),
    )
    return updated
