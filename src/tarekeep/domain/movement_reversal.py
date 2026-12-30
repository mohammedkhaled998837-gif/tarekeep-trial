"""Reversing a movement that was recorded wrongly.

Dockets get entered against the wrong party, or with the wrong count. The tool
never edits history: a reversal records the opposite movement, signed, with the
original named in its reference, so the ledger shows both what was claimed and
what corrected it.

Only an issue or a return can be reversed, and only while nothing else has
happened to the containers or lots it touched. Once a keg has moved on, undoing
the movement that sent it out is not a correction, it is a different story, and
the operator has to record it as one.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_records, periods, pool_balances
from tarekeep.domain.containers import require_container, transition
from tarekeep.domain.holdings import consume_from
from tarekeep.domain.movement_reversal_kinds import (
    refuse_second_reversal,
    require_untouched_lot,
    reverse_return,
    reverse_transfer,
)
from tarekeep.domain.movement_targets import require_held_by
from tarekeep.domain.parties import require_party
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.transitions import next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import Capability, ContainerState, MovementKind
from tarekeep.spec.models import Actor, Container, Movement, Party

REVERSIBLE = frozenset({MovementKind.ISSUE, MovementKind.RETURN, MovementKind.TRANSFER})


def reverse(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    movement_id: str,
    reason: str,
    on: date | None = None,
) -> Movement:
    """Record the opposite of an issue or a return, naming the original.

    The reversal is dated the day the original happened by default, which keeps a
    correction beside the entry it corrects. When that day is in a closed period
    the operator passes ``on`` and books it in the open month instead: the
    original month has already been reported, and changing it now would edit
    figures someone reconciled against.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    if not reason.strip():
        raise RuleViolation(
            "a reversal needs a reason",
            code="movement.missing_reason",
            movement=movement_id,
        )
    original = movement_records.by_id(connection, movement_id)
    if original.kind not in REVERSIBLE:
        raise RuleViolation(
            f"a {original.kind.value} movement cannot be reversed",
            code="movement.not_reversible",
            movement=original.id,
            kind=original.kind.value,
        )
    refuse_second_reversal(connection, original)
    when = original.occurred_on if on is None else on
    periods.require_not_before(
        when,
        floor=original.occurred_on,
        code="movement.reversal_before_original",
        subject="reversal",
    )
    if original.kind is MovementKind.ISSUE:
        return _reverse_issue(
            connection, clock, actor=actor, original=original, reason=reason, on=when
        )
    if original.kind is MovementKind.TRANSFER:
        return reverse_transfer(
            connection, clock, actor=actor, original=original, reason=reason, on=when
        )
    return reverse_return(connection, clock, actor=actor, original=original, reason=reason, on=when)


def _issue_state(
    connection: sqlite3.Connection, original: Movement
) -> tuple[Party, list[Container]]:
    """Read the issue back, refusing it unless the containers are still out with the party."""
    if original.to_party_id is None:  # pragma: no cover - an issue always has a receiver
        raise RuleViolation("the movement has no receiving party", code="movement.not_reversible")
    party = require_party(connection, original.to_party_id)
    require_untouched_lot(connection, original)
    containers = [
        require_container(connection, container_id)
        for container_id in movement_records.container_ids_for(connection, original.id)
    ]
    for container in containers:
        require_held_by(container, party)
        if container.state is not ContainerState.ISSUED:
            raise RuleViolation(
                f"{container.serial} is {container.state.value}; "
                "the issue is no longer the last word",
                code="movement.reversal_conflict",
                movement=original.id,
                serial=container.serial,
                state=container.state.value,
            )
    return party, containers


def _take_the_stock_back(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    party: Party,
    containers: list[Container],
    reversal_id: str,
    on: date,
) -> None:
    """Return the containers themselves, or the pooled balance when there were none."""
    if not containers:
        pool_balances.adjust(
            connection,
            type_id=original.type_id,
            party_id=party.id,
            delta=-original.quantity,
        )
        pool_balances.adjust(
            connection,
            type_id=original.type_id,
            party_id=None,
            delta=original.quantity,
        )
        return
    for container in containers:
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.RETURN,
            new_state=next_state(container.state, MovementKind.RETURN),
            holder_party_id=None,
            occurred_on=on,
        )
    movement_records.link_containers(
        connection,
        movement_id=reversal_id,
        container_ids=tuple(container.id for container in containers),
    )


def _close_the_lot(connection: sqlite3.Connection, *, original: Movement, reversal_id: str) -> None:
    """Consume the lot the issue opened, which is what puts the liability back."""
    lot = connection.execute(
        "SELECT id FROM deposit_holdings WHERE issue_movement_id = ?",
        (original.id,),
    ).fetchone()
    if lot is None:  # pragma: no cover - _require_untouched_lot found it a line earlier
        raise RuleViolation(
            "the issue opened no lot, so there is nothing to close",
            code="movement.not_reversible",
            movement=original.id,
        )
    consume_from(
        connection,
        holding_id=str(lot["id"]),
        quantity=original.quantity,
        movement_id=reversal_id,
        on=original.occurred_on,
    )


def _reverse_issue(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    reason: str,
    on: date,
) -> Movement:
    """Undo an issue: the containers come back and the lot it opened closes."""
    party, containers = _issue_state(connection, original)
    reversal = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.RETURN,
        type_id=original.type_id,
        quantity=original.quantity,
        from_party_id=party.id,
        to_party_id=None,
        occurred_on=on,
        reference=f"reversal of {original.id}",
        note=reason,
        reverses_movement_id=original.id,
    )
    _take_the_stock_back(
        connection,
        clock,
        actor=actor,
        original=original,
        party=party,
        containers=containers,
        reversal_id=reversal.id,
        on=on,
    )
    _close_the_lot(connection, original=original, reversal_id=reversal.id)
    return reversal
