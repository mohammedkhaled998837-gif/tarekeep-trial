"""Loss, damage, release and scrap: the movements that end a container's use.

A loss forfeits the deposit: the party's oldest lots are consumed and the value
they carried becomes a charge on their statement. Damage brings the container
back and refunds the deposit while the container waits in quarantine, and
release or scrap settles what happens to it after inspection.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from tarekeep.clock import Clock
from tarekeep.domain import movement_custody as custody
from tarekeep.domain import movement_records, pool_balances
from tarekeep.domain.containers import transition
from tarekeep.domain.holdings import consume
from tarekeep.domain.movement_targets import (
    Target,
    party_of,
    require_held_by,
    resolve,
)
from tarekeep.domain.permissions import require_capability
from tarekeep.domain.transitions import next_state
from tarekeep.spec.enums import Capability, MovementKind
from tarekeep.spec.models import Actor, Movement, Party


def write_off(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    party_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    note: str | None = None,
    allow_duplicate: bool = False,
) -> Movement:
    """Record containers as lost; the deposit they carried is forfeited."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=party_reference,
        serials=serials,
        quantity=quantity,
    )
    party = party_of(target)
    if not allow_duplicate:
        movement_records.check_docket(
            connection,
            kind=MovementKind.LOSS,
            party_id=party.id,
            type_id=target.container_type.id,
            quantity=target.quantity,
            reference=reference,
            on=occurred_on,
        )
    custody.require_held_by_then(connection, target=target, occurred_on=occurred_on)
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.LOSS,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=party.id,
        to_party_id=None,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
    )
    if target.serialised:
        for container in target.containers:
            require_held_by(container, party)
            transition(
                connection,
                clock,
                actor=actor,
                container=container,
                kind=MovementKind.LOSS,
                new_state=next_state(container.state, MovementKind.LOSS),
                holder_party_id=party.id,
                occurred_on=occurred_on,
            )
        movement_records.link_containers(
            connection,
            movement_id=movement.id,
            container_ids=tuple(container.id for container in target.containers),
        )
    else:
        pool_balances.adjust(
            connection,
            type_id=target.container_type.id,
            party_id=party.id,
            delta=-target.quantity,
        )
    consume(
        connection,
        party_id=party.id,
        type_id=target.container_type.id,
        quantity=target.quantity,
        movement_id=movement.id,
        on=occurred_on,
    )
    return movement


def _take_out_of_service(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    target: Target,
    holder: Party | None,
    movement_id: str,
    occurred_on: date,
) -> None:
    """Move the damaged containers aside, or the damaged count off the pooled balance."""
    for container in target.containers:
        if holder is not None:
            require_held_by(container, holder)
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=MovementKind.DAMAGE,
            new_state=next_state(container.state, MovementKind.DAMAGE),
            holder_party_id=None,
            occurred_on=occurred_on,
        )
    if target.containers:
        movement_records.link_containers(
            connection,
            movement_id=movement_id,
            container_ids=tuple(container.id for container in target.containers),
        )
        return
    pool_balances.adjust(
        connection,
        type_id=target.container_type.id,
        party_id=None if holder is None else holder.id,
        delta=-target.quantity,
    )


def quarantine(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    party_reference: str | None = None,
    reference: str | None = None,
    note: str | None = None,
) -> Movement:
    """Take damaged containers out of service for inspection.

    A container that comes back damaged is still the operator's problem, so a
    party that held it stops paying for it: its holding is consumed, which is
    what shows up as a refund on the statement.

    A pooled type is damaged by quantity, and the damaged count leaves the pool
    until somebody releases it back into service or scraps it: those two movements
    are what say how many are still waiting for a look.
    """
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=party_reference,
        serials=serials,
        quantity=quantity,
    )
    holder = target.party
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.DAMAGE,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=None if holder is None else holder.id,
        to_party_id=None,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
    )
    _take_out_of_service(
        connection,
        clock,
        actor=actor,
        target=target,
        holder=holder,
        movement_id=movement.id,
        occurred_on=occurred_on,
    )
    if holder is not None:
        consume(
            connection,
            party_id=holder.id,
            type_id=target.container_type.id,
            quantity=target.quantity,
            movement_id=movement.id,
            on=occurred_on,
        )
    return movement


def release(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    note: str | None = None,
) -> Movement:
    """Put inspected containers back into service."""
    return _settle(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.RELEASE,
        type_reference=type_reference,
        occurred_on=occurred_on,
        serials=serials,
        quantity=quantity,
        reference=reference,
        note=note,
    )


def scrap(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    type_reference: str,
    occurred_on: date,
    serials: tuple[str, ...] = (),
    quantity: int | None = None,
    reference: str | None = None,
    note: str | None = None,
) -> Movement:
    """Destroy inspected containers and take them out of the pool for good."""
    return _settle(
        connection,
        clock,
        actor=actor,
        kind=MovementKind.SCRAP,
        type_reference=type_reference,
        occurred_on=occurred_on,
        serials=serials,
        quantity=quantity,
        reference=reference,
        note=note,
    )


def _settle(
    connection: sqlite3.Connection,
    clock: Clock,
    *,
    actor: Actor,
    kind: MovementKind,
    type_reference: str,
    occurred_on: date,
    serials: tuple[str, ...],
    quantity: int | None,
    reference: str | None,
    note: str | None,
) -> Movement:
    """Shared body of release and scrap: a move out of quarantine, no money."""
    require_capability(actor, Capability.RECORD_MOVEMENT)
    target: Target = resolve(
        connection,
        type_reference=type_reference,
        party_reference=None,
        serials=serials,
        quantity=quantity,
    )
    movement = movement_records.insert(
        connection,
        clock,
        actor=actor,
        kind=kind,
        type_id=target.container_type.id,
        quantity=target.quantity,
        from_party_id=None,
        to_party_id=None,
        occurred_on=occurred_on,
        reference=reference,
        note=note,
    )
    for container in target.containers:
        transition(
            connection,
            clock,
            actor=actor,
            container=container,
            kind=kind,
            new_state=next_state(container.state, kind),
            holder_party_id=None,
            occurred_on=occurred_on,
        )
    if target.containers:
        movement_records.link_containers(
            connection,
            movement_id=movement.id,
            container_ids=tuple(container.id for container in target.containers),
        )
    elif kind is MovementKind.RELEASE:
        pool_balances.adjust(
            connection,
            type_id=target.container_type.id,
            party_id=None,
            delta=target.quantity,
        )
    elif kind is MovementKind.SCRAP:
        # Destroyed stock is not stock: the site's balance has to lose it, or the
        # pool keeps counting crates that no longer exist.
        pool_balances.adjust(
            connection,
            type_id=target.container_type.id,
            party_id=None,
            delta=-target.quantity,
        )
    return movement
