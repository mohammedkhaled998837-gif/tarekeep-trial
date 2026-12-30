"""Moving the containers themselves, inside a recorded movement.

A movement is written down first and the containers follow: these are the steps
that put serials into a party's hands, take them back, or hand custody over, and
they run inside the transaction the movement opened.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_records, pool_balances
from tarekeep.domain.containers import transition
from tarekeep.domain.holdings import consume, open_holding
from tarekeep.domain.movement_targets import Target, party_of, require_held_by
from tarekeep.domain.transitions import next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ContainerState, MovementKind
from tarekeep.spec.models import Actor


def require_held_by_then(
    connection: sqlite3.Connection, *, target: Target, occurred_on: date
) -> None:
    """Refuse a movement that takes back stock the party did not hold yet on that day.

    The balances say what a party holds now, so a return or a write-off dated before the issue that
    put the stock in their hands passes the balance check and lands in the ledger ahead of the
    delivery it undoes. Only pooled stock is checked here: a serial container carries its own issue
    movement, which the custody step already reads.
    """
    if target.serialised:
        return
    party = party_of(target)
    row = connection.execute(
        """
        SELECT MIN(occurred_on) FROM movements
        WHERE kind = 'issue' AND to_party_id = ? AND type_id = ?
        """,
        (party.id, target.container_type.id),
    ).fetchone()
    first = None if row is None or row[0] is None else date.fromisoformat(str(row[0])[:10])
    if first is None or occurred_on < first:
        raise RuleViolation(
            f"{party.code} was first issued {target.container_type.code} on "
            f"{first.isoformat() if first else 'no day'}, so none could come back on "
            f"{occurred_on.isoformat()}",
            code="movement.before_issue",
            party=party.code,
            type=target.container_type.code,
            occurred_on=occurred_on.isoformat(),
        )


def send_out(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    target: Target,
    occurred_on: date,
    movement_id: str,
) -> None:
    """Move the target out of the operator's hands."""
    party = party_of(target)
    if not target.serialised:
        pool_balances.transfer_between(
            connection,
            type_id=target.container_type.id,
            from_party_id=None,
            to_party_id=party.id,
            quantity=target.quantity,
        )
        return
    for container in target.containers:
        if container.state is not ContainerState.AVAILABLE:
            raise RuleViolation(
                f"{container.serial} is {container.state.value}, so it cannot be issued",
                code="container.not_available",
                serial=container.serial,
                state=container.state.value,
            )
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.ISSUE,
            new_state=next_state(container.state, MovementKind.ISSUE, destination_role=party.role),
            holder_party_id=party.id,
            occurred_on=occurred_on,
        )
    movement_records.link_containers(
        connection,
        movement_id=movement_id,
        container_ids=tuple(container.id for container in target.containers),
    )


def take_in(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    target: Target,
    occurred_on: date,
    movement_id: str,
) -> None:
    """Bring the target back into the operator's hands."""
    party = party_of(target)
    if not target.serialised:
        pool_balances.transfer_between(
            connection,
            type_id=target.container_type.id,
            from_party_id=party.id,
            to_party_id=None,
            quantity=target.quantity,
        )
        return
    for container in target.containers:
        require_held_by(container, party)
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.RETURN,
            new_state=next_state(container.state, MovementKind.RETURN),
            holder_party_id=None,
            occurred_on=occurred_on,
        )
    movement_records.link_containers(
        connection,
        movement_id=movement_id,
        container_ids=tuple(container.id for container in target.containers),
    )


def reassign_holdings(
    connection: sqlite3.Connection,
    *,
    target: Target,
    sender_id: str,
    receiver_id: str,
    movement_id: str,
    occurred_on: date,
) -> None:
    """Hand the sender's oldest lots to the receiver at their original terms."""
    consumptions = consume(
        connection,
        party_id=sender_id,
        type_id=target.container_type.id,
        quantity=target.quantity,
        movement_id=movement_id,
        on=occurred_on,
    )
    for consumption in consumptions:
        open_holding(
            connection,
            party_id=receiver_id,
            type_id=target.container_type.id,
            issue_movement_id=movement_id,
            rate_cents=consumption.rate_cents,
            quantity=consumption.quantity,
            issued_on=consumption.issued_on,
            acquired_on=occurred_on,
        )
