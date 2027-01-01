"""Reversing a transfer and a return, and the two refusals both of them share.

An issue is undone by closing the lot it opened, which stays in
:mod:`tarekeep.domain.movement_reversal`. The other two kinds move containers
between two parties and put them back in the pool, so they live here with the
checks that decide whether the original is still the last word on them.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_records, pool_balances
from tarekeep.domain.container_types import require_type
from tarekeep.domain.containers import require_container, transition
from tarekeep.domain.holdings import consume_from, open_holding
from tarekeep.domain.parties import require_active_party, require_party
from tarekeep.domain.transitions import next_state
from tarekeep.errors import RuleViolation
from tarekeep.spec.enums import ContainerState, MovementKind, Tracking
from tarekeep.spec.models import Actor, Container, Movement, Party


@dataclass(frozen=True)
class _TransferState:
    """What a transfer reversal needs: the two parties and what it moved."""

    source: Party
    target: Party
    opened: tuple[sqlite3.Row, ...]
    consumed: tuple[sqlite3.Row, ...]
    containers: tuple[Container, ...]


def _transfer_state(connection: sqlite3.Connection, original: Movement) -> _TransferState:
    """Read the transfer back, refusing it unless nothing has moved since.

    Every refusal here says the same thing: the transfer is no longer the last word on
    the stock it moved, so undoing it would be a new story rather than a correction.
    """
    if original.from_party_id is None or original.to_party_id is None:
        raise RuleViolation("the movement has no two parties", code="movement.not_reversible")
    source = require_party(connection, original.from_party_id)
    target = require_party(connection, original.to_party_id)
    opened = tuple(
        connection.execute(
            """
            SELECT id, quantity_issued, quantity_outstanding
            FROM deposit_holdings WHERE issue_movement_id = ? ORDER BY id
            """,
            (original.id,),
        ).fetchall()
    )
    if not opened:
        raise RuleViolation(
            "the transfer opened no lot at the receiver, so there is nothing to take back",
            code="movement.reversal_conflict",
            movement=original.id,
        )
    for row in opened:
        if int(row["quantity_outstanding"]) != int(row["quantity_issued"]):
            raise RuleViolation(
                f"{target.code} has already moved on part of what {original.id} handed over",
                code="movement.reversal_conflict",
                movement=original.id,
                party=target.code,
            )
    consumed = tuple(
        connection.execute(
            """
            SELECT hc.holding_id, hc.quantity, h.rate_cents, h.issued_on, h.acquired_on
            FROM holding_consumptions AS hc
            JOIN deposit_holdings AS h ON h.id = hc.holding_id
            WHERE hc.movement_id = ?
            ORDER BY hc.holding_id
            """,
            (original.id,),
        ).fetchall()
    )
    containers = tuple(
        require_container(connection, container_id)
        for container_id in movement_records.container_ids_for(connection, original.id)
    )
    for container in containers:
        if container.holder_party_id != target.id or container.state is not ContainerState.ISSUED:
            raise RuleViolation(
                f"{container.serial} is no longer where {original.id} put it",
                code="movement.reversal_conflict",
                movement=original.id,
                serial=container.serial,
                state=container.state.value,
            )
    return _TransferState(
        source=source, target=target, opened=opened, consumed=consumed, containers=containers
    )


def _hand_custody_back(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    state: _TransferState,
    reversal_id: str,
    on: date,
) -> None:
    """Move the stock back: the containers themselves, or the pooled balance."""
    for container in state.containers:
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.TRANSFER,
            new_state=next_state(
                container.state, MovementKind.TRANSFER, destination_role=state.source.role
            ),
            holder_party_id=state.source.id,
            occurred_on=on,
        )
    if state.containers:
        movement_records.link_containers(
            connection,
            movement_id=reversal_id,
            container_ids=tuple(container.id for container in state.containers),
        )
        return
    pool_balances.adjust(
        connection,
        type_id=original.type_id,
        party_id=state.target.id,
        delta=-original.quantity,
    )
    pool_balances.adjust(
        connection,
        type_id=original.type_id,
        party_id=state.source.id,
        delta=original.quantity,
    )


def _reopen_the_lots(
    connection: sqlite3.Connection,
    *,
    original: Movement,
    state: _TransferState,
    reversal_id: str,
    on: date,
) -> None:
    """Close what the transfer opened at the receiver, reopen what it consumed here."""
    for row in state.opened:
        consume_from(
            connection,
            holding_id=str(row["id"]),
            quantity=int(row["quantity_issued"]),
            movement_id=reversal_id,
            on=on,
        )
    for row in state.consumed:
        open_holding(
            connection,
            party_id=state.source.id,
            type_id=original.type_id,
            issue_movement_id=reversal_id,
            rate_cents=int(row["rate_cents"]),
            quantity=int(row["quantity"]),
            issued_on=date.fromisoformat(str(row["issued_on"])),
            acquired_on=on,
        )


def reverse_transfer(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    reason: str,
    on: date,
) -> Movement:
    """Undo a transfer: custody goes back, and the deposit with it.

    A transfer handed stock from one party to another and carried the deposit at the
    rate the first party held. Reversing it puts the stock back where it came from and
    reopens the lots it closed, at their own rates and their own dates - which is why
    the lots are reopened from the consumptions rather than at today's price.
    """
    state = _transfer_state(connection, original)
    reversal = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.TRANSFER,
        type_id=original.type_id,
        quantity=original.quantity,
        from_party_id=state.target.id,
        to_party_id=state.source.id,
        occurred_on=on,
        reference=f"reversal of {original.id}",
        note=reason,
        reverses_movement_id=original.id,
    )
    _hand_custody_back(
        connection,
        clock,
        actor=actor,
        original=original,
        state=state,
        reversal_id=reversal.id,
        on=on,
    )
    _reopen_the_lots(connection, original=original, state=state, reversal_id=reversal.id, on=on)
    return reversal


@dataclass(frozen=True)
class _ReturnState:
    """What a return reversal needs: the party, the containers, and the lots it closed."""

    party: Party
    containers: tuple[Container, ...]
    consumed: tuple[sqlite3.Row, ...]


def _return_state(connection: sqlite3.Connection, original: Movement) -> _ReturnState:
    """Read the return back, refusing it unless it is still the last word."""
    if original.from_party_id is None:  # pragma: no cover - a return always has a sender
        raise RuleViolation("the movement has no sending party", code="movement.not_reversible")
    party = require_active_party(connection, original.from_party_id)
    consumed = tuple(
        connection.execute(
            """
            SELECT hc.holding_id, hc.quantity, h.rate_cents, h.issued_on
            FROM holding_consumptions AS hc
            JOIN deposit_holdings AS h ON h.id = hc.holding_id
            WHERE hc.movement_id = ?
            ORDER BY hc.holding_id
            """,
            (original.id,),
        ).fetchall()
    )
    if not consumed:
        raise RuleViolation(
            "the return consumed no holdings, so there is nothing to reopen",
            code="movement.reversal_conflict",
            movement=original.id,
        )
    containers = tuple(
        require_container(connection, container_id)
        for container_id in movement_records.container_ids_for(connection, original.id)
    )
    expected = (
        ContainerState.LOST if original.kind is MovementKind.LOSS else ContainerState.AVAILABLE
    )
    for container in containers:
        if container.state is not expected or (
            expected is ContainerState.LOST and container.holder_party_id != party.id
        ):
            raise RuleViolation(
                f"{container.serial} is {container.state.value}; "
                f"the {original.kind.value} is no longer the last word",
                code="movement.reversal_conflict",
                movement=original.id,
                serial=container.serial,
                state=container.state.value,
            )
    return _ReturnState(party=party, containers=containers, consumed=consumed)


def _send_the_stock_back(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    state: _ReturnState,
    reversal_id: str,
    on: date,
) -> None:
    """Hand the containers out again, or take the pooled balance off the site."""
    recovered = original.kind is MovementKind.LOSS
    if not state.containers:
        if recovered and require_type(connection, original.type_id).tracking is Tracking.SERIAL:
            # Legacy aged runs closed the lots without moving the serials out of custody.
            return
        if not recovered:
            pool_balances.adjust(
                connection,
                type_id=original.type_id,
                party_id=None,
                delta=-original.quantity,
            )
        pool_balances.adjust(
            connection,
            type_id=original.type_id,
            party_id=state.party.id,
            delta=original.quantity,
        )
        return
    for container in state.containers:
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.ISSUE,
            new_state=next_state(
                ContainerState.AVAILABLE if recovered else container.state,
                MovementKind.ISSUE,
                destination_role=state.party.role,
            ),
            holder_party_id=state.party.id,
            occurred_on=on,
        )
    movement_records.link_containers(
        connection,
        movement_id=reversal_id,
        container_ids=tuple(container.id for container in state.containers),
    )


def _reopen_the_returned_lots(
    connection: sqlite3.Connection,
    *,
    original: Movement,
    state: _ReturnState,
    reversal_id: str,
    on: date,
) -> None:
    """The lots the return closed come back at their own rates and dates."""
    for row in state.consumed:
        open_holding(
            connection,
            party_id=state.party.id,
            type_id=original.type_id,
            issue_movement_id=reversal_id,
            rate_cents=int(row["rate_cents"]),
            quantity=int(row["quantity"]),
            issued_on=date.fromisoformat(str(row["issued_on"])),
            acquired_on=on,
        )


def reverse_return(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    original: Movement,
    reason: str,
    on: date,
) -> Movement:
    """Undo a return: the lots it closed open again and the containers go back out."""
    state = _return_state(connection, original)
    reversal = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.ISSUE,
        type_id=original.type_id,
        quantity=original.quantity,
        from_party_id=None,
        to_party_id=state.party.id,
        occurred_on=on,
        reference=f"reversal of {original.id}",
        note=reason,
        reverses_movement_id=original.id,
    )
    _send_the_stock_back(
        connection,
        clock,
        actor=actor,
        original=original,
        state=state,
        reversal_id=reversal.id,
        on=on,
    )
    _reopen_the_returned_lots(
        connection, original=original, state=state, reversal_id=reversal.id, on=on
    )
    return reversal


def refuse_second_reversal(connection: sqlite3.Connection, original: Movement) -> None:
    """A movement may be reversed once."""
    if connection.execute(
        "SELECT reverses_movement_id FROM movements WHERE id = ?", (original.id,)
    ).fetchone()[0]:
        raise RuleViolation(
            "a correction cannot itself be reversed", code="movement.not_reversible"
        )
    row = connection.execute(
        "SELECT id FROM movements WHERE reverses_movement_id = ?",
        (original.id,),
    ).fetchone()
    if row is not None:
        raise RuleViolation(
            f"{original.id} has already been reversed by {row['id']}",
            code="movement.already_reversed",
            movement=original.id,
            reversal=str(row["id"]),
        )


def require_untouched_lot(connection: sqlite3.Connection, original: Movement) -> None:
    """The lot an issue opened must be whole before it can be closed."""
    row = connection.execute(
        """
        SELECT quantity_issued, quantity_outstanding FROM deposit_holdings
        WHERE issue_movement_id = ?
        """,
        (original.id,),
    ).fetchone()
    if row is None:
        raise RuleViolation(
            "the issue opened no holding, so it cannot be reversed",
            code="movement.reversal_conflict",
            movement=original.id,
        )
    if int(row["quantity_outstanding"]) != int(row["quantity_issued"]):
        raise RuleViolation(
            "part of that issue has already come back. For a wrong quantity use "
            f"movements correct-quantity {original.id} with --quantity and --reason.",
            code="movement.reversal_conflict",
            movement=original.id,
            issued=int(row["quantity_issued"]),
            outstanding=int(row["quantity_outstanding"]),
        )
