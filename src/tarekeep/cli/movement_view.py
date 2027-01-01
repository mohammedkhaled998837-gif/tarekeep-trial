"""How one movement is shown, and the checks its commands share.

Every verb records a movement and then shows the same thing back, so the shape of
that line lives here once instead of once per verb.
"""

from __future__ import annotations

import sqlite3
import sys
from collections.abc import Callable
from typing import Any

from tarekeep.cli.context import AppContext
from tarekeep.cli.output import Report, emit
from tarekeep.domain.container_types import require_type
from tarekeep.domain.parties import require_party
from tarekeep.spec.enums import ReservationStatus
from tarekeep.spec.models import Movement, Reservation

Recorder = Callable[..., Movement]


def show_movement(
    context: AppContext, movement: Movement, reopened: Reservation | None = None
) -> None:
    """Report one recorded movement, and the promise it put back if there was one."""
    container_type = require_type(context.database.connection, movement.type_id)
    line = (
        f"{movement.id}  {movement.kind.value}  {movement.quantity} x {container_type.code}"
        f"  on {movement.occurred_on.isoformat()}"
    )
    payload: dict[str, Any] = {"movement": movement.payload()}
    lines = [line]
    if reopened is not None:
        payload["reservation"] = reopened.payload()
        until = reopened.expires_on.isoformat()
        lines.append(
            f"{reopened.id}  open again, {reopened.quantity} promised until {until}"
            if reopened.status is ReservationStatus.OPEN
            else f"{reopened.id}  expired, the promise ended on {until}"
        )
    emit(
        Report(payload=payload, lines=tuple(lines)),
        as_json=context.as_json,
        out=sys.stdout,
    )


def record_movement(context: AppContext, record: Recorder, /, **arguments: Any) -> None:
    """Record one movement through ``record`` and show what it did.

    Every verb signs the entry, opens one transaction and prints the same line
    afterwards; only the rule and its arguments differ. The rule arrives as the
    callable, so a verb that adds nothing of its own is one call.
    """
    signer = context.signed_in()
    with context.database.transaction() as connection:
        movement = record(connection, context.clock, actor=signer, **arguments)
    show_movement(context, movement)


def party_label(connection: sqlite3.Connection, party_id: str | None) -> str:
    """The code a reader recognises, or the site marker for the operator's own yard."""
    if party_id is None:
        return "site"
    return require_party(connection, party_id).code
